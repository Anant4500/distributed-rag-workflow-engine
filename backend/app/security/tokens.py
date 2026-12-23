"""Access tokens (signed JWTs) and refresh tokens (random strings).

Access token: short-lived and sent with every API call. It only says WHO the user is. It carries
no organization or role, so removing a member takes effect on their very next request.
Refresh token: long-lived, used only to obtain new access tokens. See services/auth.py.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.core.config import Settings
from app.core.errors import UnauthorizedError

_ALGORITHM = "HS256"
_ISSUER = "rag-engine"


def create_access_token(settings: Settings, user_id: UUID) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "iss": _ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(claims, settings.jwt_signing_key, algorithm=_ALGORITHM)


def read_access_token(settings: Settings, token: str) -> UUID:
    """Return the user ID from a valid token, otherwise raise UnauthorizedError."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_signing_key,
            algorithms=[_ALGORITHM],  # pinned: never trust the algorithm named in the token
            issuer=_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss"]},
        )
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise UnauthorizedError("invalid_token", "Your session is invalid or expired.") from exc


def new_secret() -> str:
    """For refresh tokens and invitation links."""
    return secrets.token_urlsafe(32)


def hash_secret(token: str) -> str:
    # A fast hash is fine here: unlike a password, 256 random bits cannot be guessed.
    return hashlib.sha256(token.encode()).hexdigest()
