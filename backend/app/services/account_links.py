"""What people do with a link from an email about their account: choose a new password.

The link proves one thing: whoever has it can read the mailbox of this address. See ADR 0017.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.session import get_sessionmaker, set_tenant_context
from app.models import AccountLink, EmailKind, LinkPurpose, User
from app.security.tokens import hash_secret
from app.services.auth import set_password
from app.services.emails import can_send, queue_email, send_soon

logger = logging.getLogger(__name__)


def assert_can_send() -> None:
    if not can_send():
        raise ConflictError(
            "emails_off", "This app cannot send emails. Please ask the person who runs it."
        )


# --- Forgot password ------------------------------------------------------------------------------


def request_password_reset(email: str) -> None:
    """Send a link, if there is an account. Call it after the answer was sent.

    Otherwise the time until the answer would tell whether the address has an account: only then,
    something is saved.
    """
    with get_sessionmaker()() as db:
        user = db.scalar(select(User).where(User.email == email.lower(), User.is_active))
        if user is None:
            logger.info("password link asked for an unknown address")
            return
        # RLS lets this session add an email for this person, and nothing else.
        set_tenant_context(db, user_id=user.id, organization_id=None)
        queued = queue_email(db, EmailKind.PASSWORD_RESET, user.email, user_id=user.id)
        db.commit()
        logger.info("password link asked", extra={"user_id": user.id})
    send_soon(queued)


def look_up_password_link(db: Session, secret: str) -> User:
    """Whose password the page of a link changes."""
    return _find(db, secret, LinkPurpose.PASSWORD_RESET)[1]


def reset_password(db: Session, secret: str, new: str) -> User:
    link, user = _find(db, secret, LinkPurpose.PASSWORD_RESET, lock=True)
    set_tenant_context(db, user_id=user.id, organization_id=None)
    db.delete(link)  # it works once
    # They read the email, so the address is theirs.
    user.email_confirmed_at = user.email_confirmed_at or datetime.now(UTC)
    queued = set_password(db, user, new)
    db.commit()
    logger.info("password reset", extra={"user_id": user.id})
    send_soon(queued)
    return user


# --- Links ----------------------------------------------------------------------------------------


def _find(
    db: Session, secret: str, purpose: LinkPurpose, *, lock: bool = False
) -> tuple[AccountLink, User]:
    """The link and its person. `lock` makes sure that only one request can use it."""
    unknown = NotFoundError(
        "link_not_found",
        "This link does not work. It may have been used, or replaced by a newer one.",
    )
    query = select(AccountLink).where(
        AccountLink.token_hash == hash_secret(secret), AccountLink.purpose == purpose
    )
    link = db.scalar(query)
    if link is None:
        raise unknown
    if lock:
        # The person first and then the link, like the worker that makes new links. In another
        # order, the two could wait for each other forever.
        db.execute(select(User.id).where(User.id == link.user_id).with_for_update())
        link = db.scalar(query.with_for_update().execution_options(populate_existing=True))
        if link is None:
            raise unknown  # used or replaced a moment ago
    user = db.scalar(
        select(User).where(User.id == link.user_id).execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise unknown
    if link.expires_at <= datetime.now(UTC):
        raise ConflictError("link_expired", "This link has expired. Please ask for a new one.")
    return link, user
