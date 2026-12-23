"""Register, log in, refresh, log out.

The access token goes to the browser in the JSON body and is kept in memory only. The refresh
token goes in a cookie JavaScript cannot read (httpOnly), so a script injected into the page
cannot steal the long-lived credential. SameSite=Strict stops other sites from triggering it.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Response, status

from app.core.config import Settings
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, SessionResponse, UserResponse
from app.security.dependencies import AppSettings, ClientAddress, DbSession, RequestLimits
from app.security.tokens import create_access_token
from app.services import auth as auth_service

REFRESH_COOKIE = "refresh_token"
_COOKIE_PATH = "/api/v1/auth"  # the browser sends the cookie to these endpoints only

router = APIRouter(prefix="/auth", tags=["auth"])
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def _session_response(
    response: Response, settings: Settings, user: User, refresh_token: str
) -> SessionResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=_COOKIE_PATH,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(
        access_token=create_access_token(settings, user.id),
        expires_in=settings.access_token_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limits: RequestLimits,
    address: ClientAddress,
) -> SessionResponse:
    limits.new_account(address)
    user = auth_service.register_user(db, body.email, body.password)
    return _session_response(
        response, settings, user, auth_service.start_session(db, settings, user)
    )


@router.post("/login")
def login(
    body: LoginRequest,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limits: RequestLimits,
    address: ClientAddress,
) -> SessionResponse:
    attempt = limits.sign_in(body.email, address)
    user = auth_service.authenticate(db, body.email, body.password)
    limits.forget(attempt)  # only wrong passwords count
    return _session_response(
        response, settings, user, auth_service.start_session(db, settings, user)
    )


@router.post("/refresh")
def refresh(
    response: Response, db: DbSession, settings: AppSettings, refresh_token: RefreshCookie = None
) -> SessionResponse:
    """Exchange the refresh cookie for a new access token (and a new refresh cookie)."""
    user, new_token = auth_service.rotate_session(db, settings, refresh_token)
    return _session_response(response, settings, user, new_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: DbSession, refresh_token: RefreshCookie = None) -> None:
    auth_service.end_session(db, refresh_token)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)
