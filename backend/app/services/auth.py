"""Registration, login and refresh-token rotation.

Rotation: each refresh token works once and is replaced by a new one. If an already used token
shows up again, someone has a copy, and we cannot tell the thief from the owner. So the whole
login session (the token "family") is revoked and the user must sign in again.

Exception: two browser tabs can refresh at the same instant with the same cookie. A reuse within
a few seconds is therefore treated as that race and not as theft.

Whatever begins, renews or ends sessions first locks the person (`_lock_person`). Otherwise a
session that begins at the same moment as a password change would not be seen by it, and survive it.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    UnauthorizedError,
    UnprocessableError,
)
from app.db.session import set_tenant_context
from app.models import Email, EmailKind, RefreshToken, User
from app.security.passwords import hash_password, verify_password
from app.security.tokens import hash_secret, new_secret
from app.services.emails import queue_email, send_soon

logger = logging.getLogger(__name__)

REUSE_LEEWAY = timedelta(seconds=10)
MAX_NOTICES_PER_DAY = 3


def register_user(db: Session, name: str, email: str, password: str) -> User:
    user = User(
        id=uuid.uuid4(), name=name, email=email.lower(), password_hash=hash_password(password)
    )
    db.add(user)
    try:
        # Rely on the UNIQUE constraint: a "check first, then insert" could race.
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("email_taken", "An account with this email already exists.") from exc
    set_tenant_context(db, user_id=user.id, organization_id=None)
    queued = queue_email(db, EmailKind.CONFIRM_ADDRESS, user.email, user_id=user.id)
    db.commit()
    logger.info("user registered", extra={"user_id": user.id})
    send_soon(queued)
    return user


def _lock_person(db: Session, user: User) -> bool:
    """Lock somebody until the end of the transaction, before any of their tokens. Returns whether
    their password is still the one that was read before.

    Checking a password takes a while on purpose. In this time, it can be changed.
    """
    known = user.password_hash
    db.refresh(user, with_for_update={"key_share": True})
    return user.is_active and user.password_hash == known


def _login_failed(user: User | None) -> UnauthorizedError:
    logger.warning("login failed", extra={"user_id": user.id if user else None})
    # One message for every case, so it does not reveal whether the email exists.
    return UnauthorizedError("invalid_credentials", "Incorrect email or password.")


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    password_ok = verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok or not user.is_active:
        raise _login_failed(user)
    return user


def change_password(db: Session, user: User, current: str, new: str) -> None:
    """Set a new password and end every session, also those of somebody who knew the old one."""
    is_right = verify_password(user.password_hash, current)
    if not _lock_person(db, user) or not is_right:
        logger.warning("password change refused", extra={"user_id": user.id})
        # Not 401: that would mean that the session has expired.
        raise ForbiddenError("wrong_password", "The current password is not right.")
    if new == current:
        raise UnprocessableError("same_password", "Please choose a different password.")
    queued = set_password(db, user, new)
    db.commit()
    logger.info("password changed", extra={"user_id": user.id})
    send_soon(queued)


def set_password(db: Session, user: User, new: str) -> Email | None:
    """In the caller's transaction, which must have the context of this person, and has locked them.
    All sessions end.

    Returns the email that tells them. If it was somebody else, they learn it from that.
    """
    user.password_hash = hash_password(new)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    if user.email_confirmed_at is None:
        return None  # the address may belong to somebody else, who must not be bothered
    today = db.scalar(
        select(func.count()).where(
            Email.user_id == user.id,
            Email.kind == EmailKind.PASSWORD_CHANGED,
            Email.created_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    if (today or 0) >= MAX_NOTICES_PER_DAY:
        return None  # one person must not use up the emails of the whole app
    return queue_email(db, EmailKind.PASSWORD_CHANGED, user.email, user_id=user.id)


def _issue(db: Session, settings: Settings, user_id: uuid.UUID, family_id: uuid.UUID) -> str:
    token = new_secret()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_secret(token),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        )
    )
    return token


def start_session(db: Session, settings: Settings, user: User) -> str:
    """Create the first refresh token of a new login and return it (the only time it is seen).

    `user` must be as it was when the password was checked, and not loaded again since.
    """
    if not _lock_person(db, user):
        db.rollback()
        raise _login_failed(user)
    db.execute(
        delete(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.expires_at < datetime.now(UTC)
        )
    )
    token = _issue(db, settings, user.id, family_id=uuid.uuid4())
    db.commit()
    return token


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def _lock_owner(db: Session, token: str | None) -> User | None:
    """The person whom a refresh token belongs to, locked. None if nobody has this token."""
    if not token:
        return None
    user = db.scalar(
        select(User)
        .join(RefreshToken, RefreshToken.user_id == User.id)
        .where(RefreshToken.token_hash == hash_secret(token))
    )
    if user is not None:
        _lock_person(db, user)
    return user


def rotate_session(db: Session, settings: Settings, token: str | None) -> tuple[User, str]:
    """Exchange a refresh token for a new one. Returns the user and the new token."""
    invalid = UnauthorizedError("invalid_refresh_token", "Please sign in again.")
    user = _lock_owner(db, token)
    if user is None or not user.is_active:
        raise invalid
    # If the same token arrives twice at once, the second has waited for the first.
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_secret(token)))
    now = datetime.now(UTC)
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise invalid
    if stored.used_at is not None and now - stored.used_at > REUSE_LEEWAY:
        _revoke_family(db, stored.family_id)
        db.commit()
        logger.warning("refresh token reuse: session revoked", extra={"user_id": stored.user_id})
        raise invalid
    if stored.used_at is None:
        stored.used_at = now
    new_token = _issue(db, settings, user.id, stored.family_id)
    db.commit()
    return user, new_token


def end_session(db: Session, token: str | None) -> None:
    """Log out: revoke this login session. Unknown tokens are ignored."""
    if not token or _lock_owner(db, token) is None:
        return
    family_id = db.scalar(
        select(RefreshToken.family_id).where(RefreshToken.token_hash == hash_secret(token))
    )
    if family_id is not None:
        _revoke_family(db, family_id)
        db.commit()
