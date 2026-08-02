"""
tests/test_rate_limiting.py

Covers the rate limiter added to close two audit findings:
  - No throttle on /auth/login (enables brute-force / credential stuffing)
  - No throttle on /ai/chat (unmetered LLM spend per account)

Also covers the two related fixes made alongside rate limiting:
  - Timing-safe login (unknown email no longer short-circuits before the
    password hash is verified, which previously let an attacker enumerate
    registered emails by timing /auth/login)
  - A max_length on chat messages (previously unbounded, so one request
    could be an arbitrarily large/expensive LLM call)
"""

import json
import uuid

from app.core.rate_limit import RateLimiter, chat_rate_limiter, login_rate_limiter
from app.services.auth_service import AuthService


def _reset_limiters():
    login_rate_limiter._hits.clear()
    chat_rate_limiter._hits.clear()


class TestRateLimiterUnit:
    """Pure unit tests — no DB, no HTTP."""

    def test_allows_up_to_the_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        limiter.check("k")
        limiter.check("k")
        limiter.check("k")  # 3rd is still fine

    def test_rejects_over_the_limit(self):
        import pytest
        from fastapi import HTTPException

        limiter = RateLimiter(max_requests=2, window_seconds=60)
        limiter.check("k")
        limiter.check("k")
        with pytest.raises(HTTPException) as exc_info:
            limiter.check("k")
        assert exc_info.value.status_code == 429

    def test_different_keys_have_independent_budgets(self):
        limiter = RateLimiter(max_requests=1, window_seconds=60)
        limiter.check("a")
        limiter.check("b")  # different key, not affected by "a"'s budget


class TestLoginRateLimit:
    def setup_method(self):
        _reset_limiters()

    def test_login_returns_429_after_exceeding_limit(self, client):
        for _ in range(10):
            resp = client.post(
                "/auth/login",
                data={"username": "nobody@example.com", "password": "wrong"},
            )
            assert resp.status_code == 401

        resp = client.post(
            "/auth/login",
            data={"username": "nobody@example.com", "password": "wrong"},
        )
        assert resp.status_code == 429


class TestChatRateLimit:
    def setup_method(self):
        _reset_limiters()

    def test_chat_returns_429_after_exceeding_limit(self, client, ai_user, auth_header):
        headers = auth_header(ai_user)
        for _ in range(20):
            resp = client.post(
                "/ai/chat",
                json={"connection_id": str(uuid.uuid4()), "message": "hi"},
                headers=headers,
            )
            # Each of these 404s (connection doesn't exist) — that's fine,
            # the rate limiter dependency runs before the route body either way.
            assert resp.status_code != 429

        resp = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "hi"},
            headers=headers,
        )
        assert resp.status_code == 429


class TestChatMessageLengthCap:
    def test_oversized_message_is_rejected(self, client, ai_user, auth_header):
        resp = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "x" * 4001},
            headers=auth_header(ai_user),
        )
        assert resp.status_code == 422

    def test_message_at_the_limit_is_accepted_by_schema(self, client, ai_user, auth_header):
        # 4000 chars is valid per the schema -- the request still 404s
        # (connection doesn't exist), proving it passed validation.
        resp = client.post(
            "/ai/chat",
            json={"connection_id": str(uuid.uuid4()), "message": "x" * 4000},
            headers=auth_header(ai_user),
        )
        assert resp.status_code != 422


class TestLoginTimingSafety:
    """
    Doesn't measure wall-clock time (too flaky in CI) -- instead proves the
    actual mechanism: authenticate() must call verify_password() against a
    real hash for an unknown email too, not short-circuit before it.
    """

    def test_unknown_email_still_calls_password_verification(self, monkeypatch, db_session):
        from app.repositories.role_repository import RoleRepository
        from app.repositories.user_repository import UserRepository

        calls = []
        import app.services.auth_service as auth_service_module

        original_verify = auth_service_module.verify_password

        def spy_verify(password, hashed):
            calls.append(hashed)
            return original_verify(password, hashed)

        monkeypatch.setattr(auth_service_module, "verify_password", spy_verify)

        service = AuthService(UserRepository(db_session), RoleRepository(db_session))
        from app.services.exceptions import InvalidCredentialsError
        import pytest

        with pytest.raises(InvalidCredentialsError):
            service.authenticate(email="definitely-not-registered@example.com", password="whatever")

        assert len(calls) == 1
        assert calls[0] == auth_service_module._DUMMY_PASSWORD_HASH
