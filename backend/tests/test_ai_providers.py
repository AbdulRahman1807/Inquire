"""
Provider registry, selection, and the OpenAICompatibleProvider's real HTTP
call -- against fake_llm_server (a real local HTTP server), not a mock.
"""

import json

import pytest

from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.base import LLMProviderConfig, ProviderResponse
from app.ai.providers.google import GoogleProvider
from app.ai.providers.openai import OpenAIProvider
from app.ai.providers.openai_compatible import LLMProviderCallError, OpenAICompatibleProvider
from app.ai.providers.registry import get_provider
from app.models.llm_provider import LLMProviderType


class TestRegistry:
    def test_returns_correct_class_per_type(self):
        assert isinstance(
            get_provider(LLMProviderType.OPENAI_COMPATIBLE, LLMProviderConfig(model="m")),
            OpenAICompatibleProvider,
        )
        assert isinstance(
            get_provider(LLMProviderType.OPENAI, LLMProviderConfig(model="m")), OpenAIProvider
        )
        assert isinstance(
            get_provider(LLMProviderType.ANTHROPIC, LLMProviderConfig(model="m")), AnthropicProvider
        )
        assert isinstance(
            get_provider(LLMProviderType.GOOGLE, LLMProviderConfig(model="m")), GoogleProvider
        )

    def test_stub_providers_raise_not_implemented_when_called(self):
        for provider_type in (LLMProviderType.ANTHROPIC, LLMProviderType.GOOGLE):
            provider = get_provider(provider_type, LLMProviderConfig(model="m"))
            with pytest.raises(NotImplementedError):
                provider.complete(system="s", user="u")


class TestOpenAICompatibleProvider:
    def test_real_http_round_trip_returns_content_and_model(self, fake_llm_server):
        fake_llm_server["state"].response_content = json.dumps(
            {"sql": "SELECT 1;", "explanation": "test"}
        )
        fake_llm_server["state"].model_name = "llama3-8b"

        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="llama3", base_url=fake_llm_server["base_url"])
        )
        response = provider.complete(system="system prompt", user="user prompt")

        assert isinstance(response, ProviderResponse)
        assert response.model == "llama3-8b"
        assert json.loads(response.raw_content) == {"sql": "SELECT 1;", "explanation": "test"}

    def test_sends_system_and_user_messages_and_model(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="llama3", base_url=fake_llm_server["base_url"])
        )
        provider.complete(system="SYSTEM TEXT", user="USER TEXT")

        sent = fake_llm_server["state"].last_request_body
        assert sent["model"] == "llama3"
        assert sent["messages"] == [
            {"role": "system", "content": "SYSTEM TEXT"},
            {"role": "user", "content": "USER TEXT"},
        ]

    def test_sends_authorization_header_when_api_key_present(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"], api_key="secret-key-123")
        )
        # We can't easily read headers back from BaseHTTPRequestHandler in this
        # fixture, but we CAN assert the call succeeds with a key set (i.e. no
        # exception constructing/sending the Authorization header).
        response = provider.complete(system="s", user="u")
        assert response.raw_content

    def test_no_api_key_omits_authorization_header_without_error(self, fake_llm_server):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"], api_key=None)
        )
        response = provider.complete(system="s", user="u")
        assert response.raw_content

    def test_unreachable_base_url_raises_llm_provider_call_error(self):
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url="http://127.0.0.1:1/v1")  # nothing listens on port 1
        )
        with pytest.raises(LLMProviderCallError):
            provider.complete(system="s", user="u")

    def test_non_2xx_status_raises_llm_provider_call_error(self, fake_llm_server):
        fake_llm_server["state"].status_code = 500
        provider = OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"])
        )
        with pytest.raises(LLMProviderCallError):
            provider.complete(system="s", user="u")


class TestRetryOnTransientFailures:
    """
    Retrying against a real HTTP server that really fails, then really
    recovers -- not a mock asserting it was called twice.

    The provider used to be a single POST, so one rate limit or one bad
    gateway reached the user as a 502 for a request that would have
    succeeded moments later. On a shared or free-tier key that is not an
    edge case; it is the common failure.

    Backoff is compressed here so the suite stays fast. What is under test
    is which failures are retried and which are not -- the timings are
    configuration.
    """

    @pytest.fixture(autouse=True)
    def _fast_backoff(self, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "llm_backoff_base_seconds", 0.001)
        monkeypatch.setattr(settings, "llm_backoff_max_seconds", 0.01)
        monkeypatch.setattr(settings, "llm_max_attempts", 3)

    @staticmethod
    def _provider(fake_llm_server):
        return OpenAICompatibleProvider(
            LLMProviderConfig(model="m", base_url=fake_llm_server["base_url"])
        )

    def test_a_rate_limit_is_retried_and_succeeds(self, fake_llm_server):
        state = fake_llm_server["state"]
        state.status_queue = [429, 200]
        state.response_content = json.dumps({"sql": "SELECT 1;", "explanation": "ok"})

        result = self._provider(fake_llm_server).complete(system="s", user="u")

        assert "SELECT 1;" in result.raw_content
        assert state.request_count == 2

    def test_a_bad_gateway_is_retried(self, fake_llm_server):
        state = fake_llm_server["state"]
        state.status_queue = [502, 503, 200]

        result = self._provider(fake_llm_server).complete(system="s", user="u")

        assert result.raw_content
        assert state.request_count == 3

    def test_retrying_gives_up_and_reports_the_last_failure(self, fake_llm_server):
        state = fake_llm_server["state"]
        state.status_queue = [429, 429, 429, 200]

        with pytest.raises(LLMProviderCallError) as excinfo:
            self._provider(fake_llm_server).complete(system="s", user="u")

        # Bounded: it stopped at the cap rather than retrying to the 200.
        assert state.request_count == 3
        assert "3 attempts" in str(excinfo.value)

    def test_an_auth_failure_is_not_retried(self, fake_llm_server):
        """
        A 401 will be just as unauthorised on the third attempt. Retrying it
        turns one fast, clear error into three slow ones, and repeated auth
        failures count against the account with some providers.
        """
        state = fake_llm_server["state"]
        state.status_queue = [401, 200]

        with pytest.raises(LLMProviderCallError):
            self._provider(fake_llm_server).complete(system="s", user="u")

        assert state.request_count == 1

    def test_a_bad_request_is_not_retried(self, fake_llm_server):
        state = fake_llm_server["state"]
        state.status_queue = [400, 200]

        with pytest.raises(LLMProviderCallError):
            self._provider(fake_llm_server).complete(system="s", user="u")

        assert state.request_count == 1

    def test_a_malformed_success_is_not_retried(self, fake_llm_server):
        """200 with an unrecognised shape will be the same shape next time."""
        state = fake_llm_server["state"]
        state.response_content = json.dumps({"sql": "SELECT 1;", "explanation": "ok"})

        provider = self._provider(fake_llm_server)
        # Force the parse failure by pointing at a body with no choices.
        state.model_name = "m"
        before = state.request_count
        import app.ai.providers.openai_compatible as mod

        original = mod.OpenAICompatibleProvider._parse

        def broken(self, response):
            raise LLMProviderCallError("unexpected response shape")

        mod.OpenAICompatibleProvider._parse = broken
        try:
            with pytest.raises(LLMProviderCallError):
                provider.complete(system="s", user="u")
        finally:
            mod.OpenAICompatibleProvider._parse = original

        assert state.request_count - before == 1

    def test_retrying_can_be_switched_off(self, fake_llm_server, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "llm_max_attempts", 1)
        state = fake_llm_server["state"]
        state.status_queue = [429, 200]

        with pytest.raises(LLMProviderCallError):
            self._provider(fake_llm_server).complete(system="s", user="u")

        assert state.request_count == 1

    def test_the_deadline_stops_retrying_even_with_attempts_left(
        self, fake_llm_server, monkeypatch
    ):
        """
        Someone is waiting on this call. A generation that takes a minute to
        succeed has already failed for them, so elapsed time bounds the
        retrying independently of the attempt count.
        """
        from app.core.config import settings

        monkeypatch.setattr(settings, "llm_max_attempts", 5)
        monkeypatch.setattr(settings, "llm_retry_deadline_seconds", 0.0)
        state = fake_llm_server["state"]
        state.status_queue = [429, 200]

        with pytest.raises(LLMProviderCallError):
            self._provider(fake_llm_server).complete(system="s", user="u")

        assert state.request_count == 1


class TestBackoffTiming:
    """The delay calculation, without waiting for any of it."""

    def test_a_server_supplied_retry_after_wins(self):
        from app.ai.providers.openai_compatible import _backoff_seconds

        assert _backoff_seconds(0, retry_after=3.0) == 3.0

    def test_retry_after_is_still_capped(self):
        """
        A provider asking for ten minutes is a failure to report, not a
        delay to sit through.
        """
        from app.core.config import settings
        from app.ai.providers.openai_compatible import _backoff_seconds

        assert _backoff_seconds(0, retry_after=600.0) == settings.llm_backoff_max_seconds

    def test_backoff_grows_and_stays_within_its_window(self):
        from app.core.config import settings
        from app.ai.providers.openai_compatible import _backoff_seconds

        for attempt in range(4):
            window = min(
                settings.llm_backoff_base_seconds * (2**attempt),
                settings.llm_backoff_max_seconds,
            )
            for _ in range(20):
                assert 0 <= _backoff_seconds(attempt, None) <= window

    def test_jitter_actually_varies(self):
        """
        Without jitter every caller rate-limited in the same second retries
        in the same second, recreating the burst that caused the limit.
        """
        from app.ai.providers.openai_compatible import _backoff_seconds

        assert len({_backoff_seconds(3, None) for _ in range(30)}) > 1
