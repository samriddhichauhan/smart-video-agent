"""Password hashing and token primitives.

* Passwords: Argon2id (argon2-cffi), with automatic rehash when parameters change.
* Access tokens: short-lived signed JWTs (HS256) carrying ``sub``, ``jti``, ``iat``, ``exp``.
* Refresh tokens: random opaque strings; only their SHA-256 hash is stored.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from core.config import Settings, get_settings
from core.exceptions import ConfigurationError
from core.logging_config import get_logger

logger = get_logger(__name__)

JWT_ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32

_hasher = PasswordHasher()  # Argon2id with library-recommended parameters
# Used to equalize timing when the email doesn't exist (prevents user enumeration).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


# ---------------------------------------------------------------- passwords

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


# ---------------------------------------------------------------- secrets

@lru_cache(maxsize=1)
def _ephemeral_secret() -> str:
    logger.warning(
        "JWT_SECRET_KEY is not set: using a random key for this process. "
        "All tokens become invalid on restart. Set JWT_SECRET_KEY in production."
    )
    return secrets.token_urlsafe(48)


def get_jwt_secret(settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    secret = settings.jwt_secret_key
    if not secret:
        if settings.is_production:
            raise ConfigurationError("JWT_SECRET_KEY must be set when APP_ENV=production.")
        return _ephemeral_secret()
    if len(secret) < MIN_SECRET_LENGTH:
        raise ConfigurationError(f"JWT_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters.")
    return secret


# ---------------------------------------------------------------- access tokens

@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    jti: str
    issued_at: datetime
    expires_at: datetime


class InvalidTokenError(Exception):
    pass


def create_access_token(user_id: uuid.UUID, settings: Settings | None = None) -> tuple[str, AccessClaims]:
    settings = settings or get_settings()
    now = datetime.now(timezone.utc)
    claims = AccessClaims(
        user_id=user_id,
        jti=uuid.uuid4().hex,
        issued_at=now,
        expires_at=now + timedelta(minutes=settings.access_token_minutes),
    )
    payload = {
        "sub": str(user_id),
        "type": "access",
        "jti": claims.jti,
        "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()),
        "exp": int(claims.expires_at.timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(settings), algorithm=JWT_ALGORITHM), claims


def decode_access_token(token: str, settings: Settings | None = None) -> AccessClaims:
    settings = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(settings),
            algorithms=[JWT_ALGORITHM],  # pin the algorithm: rejects "none" and alg confusion
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "jti", "iat", "exp", "iss", "type"]},
        )
        if payload.get("type") != "access":
            raise InvalidTokenError("wrong token type")
        return AccessClaims(
            user_id=uuid.UUID(payload["sub"]),
            jti=str(payload["jti"]),
            issued_at=datetime.fromtimestamp(payload["iat"], timezone.utc),
            expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc),
        )
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


# ---------------------------------------------------------------- refresh tokens

def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

