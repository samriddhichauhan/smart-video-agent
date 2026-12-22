"""FastAPI dependency providers.

Tests override these with ``app.dependency_overrides`` or pass fakes to
``create_app`` to inject services, a job manager or a test database.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from api.auth_service import authenticate_access_token
from api.errors import AuthenticationError
from api.jobs import JobManager
from api.security import AccessClaims
from api.services import AIServices
from core.config import Settings, get_settings
from db.models import User

_bearer = HTTPBearer(auto_error=False, description="Access token from /api/v1/auth/login")


def get_app_settings() -> Settings:
    return get_settings()


def get_ai_services(request: Request) -> AIServices:
    return request.app.state.ai_services


def get_job_manager(request: Request) -> JobManager:
    return request.app.state.job_manager


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


@dataclass
class CurrentUser:
    user: User
    claims: AccessClaims

    @property
    def id(self):
        return self.user.id


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    """Require a valid, unrevoked access token. Used by every private endpoint."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Not authenticated.")
    user, claims = authenticate_access_token(db, credentials.credentials)
    return CurrentUser(user=user, claims=claims)
