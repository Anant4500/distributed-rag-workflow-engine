"""Register, log in, refresh, log out.

The access token goes to the browser in the JSON body and is kept in memory only. The refresh
token goes in a cookie JavaScript cannot read (httpOnly), so a script injected into the page
cannot steal the long-lived credential. SameSite=Strict stops other sites from triggering it.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import User
from app.schemas.auth import (
    AccountLinkLookUp,
    AccountLinkResponse,
    LoginRequest,
    PasswordChange,
    PasswordForgotten,
    PasswordReset,
    RegisterRequest,
    SessionResponse,
    UserResponse,
)
from app.security.dependencies import (
    AppSettings,
    ClientAddress,
    CurrentUser,
    DbSession,
    RequestLimits,
)
from app.security.tokens import create_access_token
from app.services import account_links
from app.services import auth as auth_service

REFRESH_COOKIE = "refresh_token"
_COOKIE_PATH = "/api/v1/auth"  # the browser sends the cookie to these endpoints only

router = APIRouter(prefix="/auth", tags=["auth"])
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        must_confirm_email=account_links.must_confirm(user),
        created_at=user.created_at,
    )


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
        user=user_response(user),
    )


def new_session(response: Response, settings: Settings, db: Session, user: User) -> SessionResponse:
    """Sign somebody in who has just proved who they are."""
    return _session_response(
        response, settings, user, auth_service.start_session(db, settings, user)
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
    user = auth_service.register_user(db, body.name, body.email, body.password)
    return new_session(response, settings, db, user)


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
    return new_session(response, settings, db, user)


@router.post("/refresh")
def refresh(
    response: Response, db: DbSession, settings: AppSettings, refresh_token: RefreshCookie = None
) -> SessionResponse:
    """Exchange the refresh cookie for a new access token (and a new refresh cookie)."""
    user, new_token = auth_service.rotate_session(db, settings, refresh_token)
    return _session_response(response, settings, user, new_token)


@router.post("/password")
def change_password(
    body: PasswordChange,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    limits: RequestLimits,
    address: ClientAddress,
) -> SessionResponse:
    """Choose a new password. You stay signed in here, and are signed out everywhere else."""
    attempt = limits.sign_in(user.email, address)  # the old one could be guessed here, too
    auth_service.change_password(db, user, body.current_password, body.new_password)
    limits.forget(attempt)
    return new_session(response, settings, db, user)


@router.post("/password/forgot", status_code=status.HTTP_204_NO_CONTENT)
def forgot_password(
    body: PasswordForgotten,
    background: BackgroundTasks,
    limits: RequestLimits,
    address: ClientAddress,
) -> None:
    """Get a link by email. The answer is always the same, and says nothing about the address."""
    account_links.assert_can_send()
    limits.account_email("password", body.email, address)
    background.add_task(account_links.request_password_reset, body.email)


@router.post("/password/link")
def look_up_password_link(
    body: AccountLinkLookUp, db: DbSession, limits: RequestLimits, address: ClientAddress
) -> AccountLinkResponse:
    """Whether a link from an email still works, and for which account."""
    limits.account_link(address)
    return AccountLinkResponse(email=account_links.look_up_password_link(db, body.secret).email)


@router.post("/password/reset")
def reset_password(
    body: PasswordReset, db: DbSession, limits: RequestLimits, address: ClientAddress
) -> AccountLinkResponse:
    """Choose a new password with a link. Everybody is signed out, and you sign in with it."""
    limits.account_link(address)
    user = account_links.reset_password(db, body.secret, body.new_password)
    limits.allow_sign_in_again(user.email, address)
    return AccountLinkResponse(email=user.email)


@router.post("/email/send-link", status_code=status.HTTP_204_NO_CONTENT)
def send_confirmation(
    user: CurrentUser, db: DbSession, limits: RequestLimits, address: ClientAddress
) -> None:
    """Get the link to confirm your address again. The old one stops working."""
    account_links.assert_can_send()
    limits.account_email("confirm", user.email, address)
    account_links.send_confirmation(db, user)


@router.post("/email/confirm")
def confirm_email(
    body: AccountLinkLookUp,
    user: CurrentUser,
    db: DbSession,
    limits: RequestLimits,
    address: ClientAddress,
) -> UserResponse:
    """Confirm your address with the link from the email, while you are signed in."""
    limits.account_link(address)
    account_links.confirm_address(db, user, body.secret)
    return user_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: DbSession, refresh_token: RefreshCookie = None) -> None:
    auth_service.end_session(db, refresh_token)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)
