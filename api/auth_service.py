"""Registration, login, token refresh/rotation, logout and revocation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.errors import AuthenticationError, EmailTakenError
from api.security import (
    AccessClaims,
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    password_needs_rehash,
    verify_password,
)
from core.config import get_settings
from core.logging_config import get_logger
from db.models import RefreshToken, RevokedAccessToken, User

logger = get_logger(__name__)

INVALID_CREDENTIALS = "Invalid email or password."
INVALID_REFRESH = "Invalid or expired refresh token."


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return email.strip().lower()


# ---------------------------------------------------------------- registration / login

def register_user(db: Session, email: str, password: str, display_name: str | None = None) -> User:
    email = normalize_email(email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise EmailTakenError("An account with this email already exists.")
    user = User(email=email, password_hash=hash_password(password), display_name=display_name)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent registration with the same email
        db.rollback()
        raise EmailTakenError("An account with this email already exists.") from exc
    logger.info("Registered user %s", user.id)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    # verify_password runs a full Argon2 check even when the user doesn't exist,
    # so response time doesn't reveal which emails are registered.
    if not verify_password(password, user.password_hash if user else None) or not user or not user.is_active:
        raise AuthenticationError(INVALID_CREDENTIALS)
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def _issue_tokens(db: Session, user: User, family_id: uuid.UUID, user_agent: str | None) -> tuple[TokenPair, RefreshToken]:
    settings = get_settings()
    access_token, claims = create_access_token(user.id, settings)
    raw_refresh = new_refresh_token()
    row = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        family_id=family_id,
        expires_at=_now() + timedelta(days=settings.refresh_token_days),
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(row)
    db.flush()
    return TokenPair(access_token, raw_refresh, claims.expires_at, row.expires_at), row


def login(db: Session, email: str, password: str, user_agent: str | None = None) -> TokenPair:
    user = authenticate_user(db, email, password)
    user.last_login_at = _now()
    pair, _ = _issue_tokens(db, user, uuid.uuid4(), user_agent)
    db.commit()
    logger.info("User %s logged in", user.id)
    return pair


# ---------------------------------------------------------------- refresh (rotation + reuse detection)

def refresh_tokens(db: Session, raw_refresh: str, user_agent: str | None = None) -> TokenPair:
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_refresh)))
    if row is None:
        raise AuthenticationError(INVALID_REFRESH)

    if row.revoked_at is not None:
        # A revoked token is being reused: it may have been stolen. Kill the whole family.
        _revoke_family(db, row.family_id)
        db.commit()
        logger.warning("Refresh token reuse detected for user %s; family revoked", row.user_id)
        raise AuthenticationError(INVALID_REFRESH)

    user = db.get(User, row.user_id)
    if row.expires_at <= _now() or user is None or not user.is_active:
        raise AuthenticationError(INVALID_REFRESH)

    pair, new_row = _issue_tokens(db, user, row.family_id, user_agent)
    row.revoked_at = _now()
    row.replaced_by_id = new_row.id
    db.commit()
    return pair


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


# ---------------------------------------------------------------- logout / revocation

def _deny_access_token(db: Session, claims: AccessClaims) -> None:
    if db.get(RevokedAccessToken, claims.jti) is None:
        db.add(RevokedAccessToken(jti=claims.jti, user_id=claims.user_id, expires_at=claims.expires_at))


def logout(db: Session, user: User, claims: AccessClaims, raw_refresh: str | None) -> None:
    """Revoke the current access token and (if given) the refresh token's family."""
    _deny_access_token(db, claims)
    if raw_refresh:
        row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_refresh)))
        # Only the owner can revoke their token; someone else's token is silently ignored.
        if row is not None and row.user_id == user.id:
            _revoke_family(db, row.family_id)
    db.commit()
    logger.info("User %s logged out", user.id)


def logout_all(db: Session, user: User, claims: AccessClaims) -> None:
    """Revoke every refresh token and every access token issued so far."""
    _deny_access_token(db, claims)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    # JWT iat has 1-second precision; truncate so tokens issued later in this same
    # second (e.g. an immediate re-login) are still accepted.
    user.tokens_valid_after = _now().replace(microsecond=0)
    db.commit()
    logger.info("User %s logged out of all sessions", user.id)


def purge_expired_tokens(db: Session) -> int:
    """Housekeeping: delete expired deny-list entries and refresh tokens."""
    now = _now()
    n = db.execute(delete(RevokedAccessToken).where(RevokedAccessToken.expires_at < now)).rowcount
    n += db.execute(delete(RefreshToken).where(RefreshToken.expires_at < now)).rowcount
    db.commit()
    return n


# ---------------------------------------------------------------- request authentication

def authenticate_access_token(db: Session, token: str) -> tuple[User, AccessClaims]:
    try:
        claims = decode_access_token(token)
    except InvalidTokenError:
        raise AuthenticationError("Invalid or expired access token.")

    if db.get(RevokedAccessToken, claims.jti) is not None:
        raise AuthenticationError("This access token has been revoked.")

    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired access token.")
    if user.tokens_valid_after and claims.issued_at < user.tokens_valid_after:
        raise AuthenticationError("This access token has been revoked.")
    return user, claims
