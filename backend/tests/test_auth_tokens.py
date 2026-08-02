from datetime import timedelta

import pytest

from app.auth.tokens import InvalidTokenError, create_access_token, decode_access_token


class TestTokenExpiry:
    def test_valid_token_decodes(self):
        token = create_access_token(subject="11111111-1111-1111-1111-111111111111")
        payload = decode_access_token(token)
        assert payload.sub == "11111111-1111-1111-1111-111111111111"

    def test_expired_token_is_rejected(self):
        token = create_access_token(
            subject="11111111-1111-1111-1111-111111111111",
            expires_delta=timedelta(seconds=-1),
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(token)

    def test_tampered_token_is_rejected(self):
        token = create_access_token(subject="11111111-1111-1111-1111-111111111111")
        with pytest.raises(InvalidTokenError):
            decode_access_token(token + "tampered")


class TestExpiredTokenOverAPI:
    def test_expired_token_gets_401_not_500(self, client, make_user):
        user = make_user()
        expired_token = create_access_token(subject=user.id, expires_delta=timedelta(seconds=-1))

        response = client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"})

        assert response.status_code == 401
