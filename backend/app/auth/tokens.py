"""
JWT issuance and verification for authentication.

Only access tokens are implemented. The `type` claim leaves room to add
refresh tokens later without changing how existing tokens are decoded.
"""

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from jose import JWTError, jwt
from pydantic import BaseModel

from app.core.config import settings

TOKEN_TYPE_ACCESS = "access"


class TokenPayload(BaseModel):
    sub: str
    iat: datetime
    exp: datetime
    type: str


class InvalidTokenError(Exception):
    """Raised when a token is missing, malformed, expired, or of the wrong type."""


def create_access_token(
    subject: UUID | str,
    expires_delta: timedelta | None = None,
) -> str:
    """Issue a signed JWT access token for the given subject (typically a user id)."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))

    claims: dict[str, Any] = {
        "sub": str(subject),
        "iat": now,
        "exp": expire,
        "type": TOKEN_TYPE_ACCESS,
    }

    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> TokenPayload:
    """Verify signature/expiry and return the decoded payload, or raise InvalidTokenError."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise InvalidTokenError("Token is invalid or expired") from exc

    if payload.get("type") != TOKEN_TYPE_ACCESS:
        raise InvalidTokenError("Token is not an access token")

    return TokenPayload(**payload)
