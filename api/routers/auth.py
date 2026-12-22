"""Registration, login, token refresh and logout."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from api import auth_service
from api.dependencies import CurrentUser, get_current_user, get_db
from api.schemas import (
    ErrorResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_401 = {401: {"model": ErrorResponse, "description": "Invalid credentials or token"}}


def _token_response(pair: auth_service.TokenPair) -> TokenResponse:
    expires_in = int((pair.access_expires_at - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=max(expires_in, 0),
        refresh_expires_at=pair.refresh_expires_at,
    )


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Email already registered"}},
    summary="Create an account",
)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> UserOut:
    user = auth_service.register_user(db, body.email, body.password, body.display_name)
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse, responses=_401, summary="Log in and get tokens")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    pair = auth_service.login(db, body.email, body.password, request.headers.get("user-agent"))
    return _token_response(pair)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses=_401,
    summary="Exchange a refresh token for a new token pair",
    description="Refresh tokens are single-use: each call returns a new refresh token and "
                "revokes the old one. Reusing an old token revokes the whole session.",
)
def refresh(body: RefreshRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    pair = auth_service.refresh_tokens(db, body.refresh_token, request.headers.get("user-agent"))
    return _token_response(pair)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_401,
    summary="Revoke the current access token and refresh token",
)
def logout(
    body: LogoutRequest | None = None,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    auth_service.logout(db, db.merge(current.user), current.claims, body.refresh_token if body else None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_401,
    summary="Log out of every session on every device",
)
def logout_all(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    auth_service.logout_all(db, db.merge(current.user), current.claims)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut, responses=_401, summary="Current user")
def me(current: CurrentUser = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current.user)
