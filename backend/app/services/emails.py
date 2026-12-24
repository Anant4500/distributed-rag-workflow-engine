"""Sending emails, without losing one and without making anybody wait. See ADR 0017.

    a request -> a row in `emails`, in the same transaction -> message -> worker
    worker    -> claim -> make a new link -> mail server -> "sent"
    sweep     -> every 30 s: which emails are past their due_at? -> send the message again

This is the same idea as for documents (ADR 0007): PostgreSQL knows what has to be done, and Redis
only carries the message "look at email X".

The link is made here, just before sending, and only its hash is stored. So no list, message or log
ever contains a link that works.
"""

import logging
import random
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, parseaddr
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError
from app.db.session import get_sessionmaker, set_tenant_context
from app.models import (
    AccountLink,
    Color,
    Email,
    EmailKind,
    EmailStatus,
    Invitation,
    LinkPurpose,
    Organization,
    User,
)
from app.security.tokens import hash_secret, new_secret
from app.services.email_texts import as_html, as_plain, text_for
from app.services.mailer import Mailer, MailerError
from app.services.rate_limits import Attempt, RateLimiter

logger = logging.getLogger(__name__)

TASK_NAME = "emails.send"
QUEUE = "emails"  # only a worker that knows the password of the mail server listens to it

MAX_ATTEMPTS = 5
LEASE = timedelta(minutes=2)  # longer than the worker may take for one email
MESSAGE_GRACE = timedelta(minutes=2)  # how long to wait before assuming a message was lost

PASSWORD_LINK_LIFETIME = timedelta(minutes=30)
CONFIRM_LINK_LIFETIME = timedelta(hours=24)
INVITATION_LIFETIME = timedelta(days=7)

# After this time, nobody expects the email any more, and it would only confuse.
_TOO_LATE = {
    EmailKind.PASSWORD_RESET: timedelta(hours=1),
    EmailKind.CONFIRM_ADDRESS: timedelta(days=1),
    EmailKind.PASSWORD_CHANGED: timedelta(days=1),
    EmailKind.INVITATION: timedelta(days=3),
    EmailKind.REQUEST_ACCEPTED: timedelta(days=1),
    EmailKind.REQUEST_REJECTED: timedelta(days=1),
}
# People wait for these at the screen. A part of the daily number is kept free for them.
_URGENT = {EmailKind.PASSWORD_RESET, EmailKind.CONFIRM_ADDRESS, EmailKind.PASSWORD_CHANGED}


def can_send() -> bool:
    return get_settings().email_delivery == "smtp"


# --- Asking for an email --------------------------------------------------------------------------


def queue_email(
    db: Session,
    kind: EmailKind,
    recipient: str,
    *,
    user_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    invitation_id: uuid.UUID | None = None,
) -> Email | None:
    """Add an email to the caller's transaction, so that it is sent only if the rest is saved.

    After the commit, pass it to `send_soon`. Returns None if this app sends no emails.
    """
    if not can_send():
        return None
    email = Email(
        id=uuid.uuid4(),
        kind=kind,
        recipient=recipient,
        user_id=user_id,
        organization_id=organization_id,
        invitation_id=invitation_id,
        due_at=datetime.now(UTC) + MESSAGE_GRACE,
    )
    db.add(email)
    return email


def send_soon(*emails: Email | None) -> None:
    """Tell the worker. Never fails the request: if Redis is down, the sweep does it later."""
    _tell_worker((email.id, email.user_id, email.organization_id) for email in emails if email)


def _tell_worker(rows: Iterable[Any]) -> int:
    from worker.celery_app import celery_app

    count = 0
    for email_id, user_id, organization_id in rows:
        ids = [str(value) if value else None for value in (email_id, user_id, organization_id)]
        try:
            celery_app.send_task(TASK_NAME, args=ids, queue=QUEUE, retry=False)
        except Exception:
            logger.exception("could not queue email; the sweep will", extra={"email_id": email_id})
        count += 1
    return count


def sweep_emails(max_emails: int = 100) -> int:
    """Send the message again for emails that are past their time (see migration 0012)."""
    with get_sessionmaker()() as db:
        rows = db.execute(
            text(
                "SELECT email_id, user_id, organization_id FROM app_requeue_overdue_emails(:count)"
            ),
            {"count": max_emails},
        ).all()
        db.commit()
    return _tell_worker(rows)


def left_today(db: Session, organization_id: uuid.UUID) -> int:
    """How many emails may still be sent for this organization in these 24 hours.

    Anybody can create an organization and write any addresses into it. Without this number, the app
    could be used to send unwanted emails to strangers.
    """
    count = db.scalar(
        select(func.count()).where(
            Email.organization_id == organization_id,
            Email.created_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    return max(0, get_settings().emails_per_organization_per_day - (count or 0))


# --- In the worker --------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Claim:
    """The right to send one email. `attempt` tells whether somebody else has taken over."""

    id: uuid.UUID
    user_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    attempt: int
    kind: EmailKind
    created_at: datetime


class _LostError(Exception):
    """The email was deleted, or another worker has it now."""


def send_email(
    email_id: uuid.UUID,
    user_id: uuid.UUID | None,
    organization_id: uuid.UUID | None,
    mailer: Mailer,
    limits: RateLimiter,
) -> None:
    with get_sessionmaker()() as db:
        # RLS shows an email only together with the person or the organization that it belongs to.
        set_tenant_context(db, user_id=user_id, organization_id=organization_id)
        claim = _claim(db, email_id)
        if claim is None:
            return
        try:
            _send(db, claim, mailer, limits)
        except _LostError:
            db.rollback()
            logger.warning("email was deleted or taken over", extra={"email_id": email_id})


def _claim(db: Session, email_id: uuid.UUID) -> _Claim | None:
    email = db.scalar(select(Email).where(Email.id == email_id).with_for_update())
    if email is None or email.status != EmailStatus.QUEUED:
        # Canceled, or the message came twice.
        logger.info("nothing to send", extra={"email_id": email_id})
        return None
    if email.attempts >= MAX_ATTEMPTS:
        # Only possible if workers kept dying on it.
        _finish(email, "gave_up")
        db.commit()
        return None
    email.status = EmailStatus.SENDING
    email.attempts += 1
    email.due_at = datetime.now(UTC) + LEASE
    db.commit()
    return _Claim(
        email.id,
        email.user_id,
        email.organization_id,
        email.attempts,
        email.kind,
        email.created_at,
    )


def _locked(db: Session, claim: _Claim) -> Email:
    """The row, if this worker may still change it."""
    email = db.scalar(
        select(Email)
        .where(Email.id == claim.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if email is None or email.status != EmailStatus.SENDING or email.attempts != claim.attempt:
        raise _LostError
    return email


def _finish(email: Email, error_code: str | None) -> None:
    email.status = EmailStatus.FAILED if error_code else EmailStatus.SENT
    email.error_code = error_code
    email.sent_at = None if error_code else datetime.now(UTC)


def _send(db: Session, claim: _Claim, mailer: Mailer, limits: RateLimiter) -> None:
    log = {"email_id": claim.id, "kind": claim.kind}  # never the address or the link
    refusal = None
    if not can_send():
        refusal = "switched_off"
    elif datetime.now(UTC) - claim.created_at > _TOO_LATE[claim.kind]:
        refusal = "too_late"
    if refusal is None:
        try:
            counted = limits.email(is_urgent=claim.kind in _URGENT)
        except TooManyRequestsError as exc:
            _postpone(db, claim, exc.retry_after)
            return
        try:
            message = _write(db, claim)
            if message is not None:
                mailer.send(message)  # without a transaction: this can take seconds
        except _LostError:
            limits.forget(counted)
            raise
        except Exception as exc:
            _failed(db, claim, limits, counted, exc)
            return
        if message is None:
            limits.forget(counted)
            refusal = "not_needed"
    _finish(_locked(db, claim), refusal)
    db.commit()
    if refusal is None:
        logger.info("email sent", extra=log)
    else:
        logger.info("email not sent", extra=log | {"reason": refusal})


def _failed(
    db: Session, claim: _Claim, limits: RateLimiter, counted: Attempt, exc: Exception
) -> None:
    """Also for something unexpected, such as the time limit of the worker. Only the kind of error
    is logged: its text can contain the address."""
    db.rollback()
    error = exc if isinstance(exc, MailerError) else MailerError("failed", try_again=True)
    if error.try_again:
        limits.forget(counted)  # nothing was sent
    _retry_or_give_up(db, claim, error)
    logger.warning(
        "email not sent",
        extra={
            "email_id": claim.id,
            "kind": claim.kind,
            "reason": error.code,
            "error": type(exc).__name__,
        },
    )


def _postpone(db: Session, claim: _Claim, seconds: int) -> None:
    """The daily number is reached. That is no failed attempt."""
    email = _locked(db, claim)
    email.status = EmailStatus.QUEUED
    email.attempts -= 1
    email.due_at = datetime.now(UTC) + timedelta(seconds=max(seconds, 60))
    db.commit()


def _retry_or_give_up(db: Session, claim: _Claim, error: MailerError) -> None:
    email = _locked(db, claim)
    if not error.try_again or claim.attempt >= MAX_ATTEMPTS:
        _finish(email, error.code)
    else:
        # About 30 s, 2 min, 8 min and 32 min. The random part keeps many of them apart.
        delay = 30 * 4 ** (claim.attempt - 1) * random.uniform(1, 1.25)  # noqa: S311
        email.status = EmailStatus.QUEUED
        email.error_code = error.code
        email.due_at = datetime.now(UTC) + timedelta(seconds=delay)
    db.commit()


# --- What is in it --------------------------------------------------------------------------------


def _write(db: Session, claim: _Claim) -> EmailMessage | None:
    """The finished email with a new link, or None if nobody needs it any more."""
    website = get_settings().website_url.rstrip("/")
    organization, color = None, None
    if claim.organization_id:
        # The organization first and then its invitations, as everywhere (see joining._open).
        organization = db.scalar(
            select(Organization).where(Organization.id == claim.organization_id).with_for_update()
        )
        if organization is None:
            raise _LostError
        color = Color(organization.color)
    email = _locked(db, claim)
    secret = None

    if claim.kind is EmailKind.INVITATION:
        invitation = db.scalar(
            select(Invitation)
            .where(
                Invitation.id == email.invitation_id,
                Invitation.organization_id == claim.organization_id,
            )
            .with_for_update()
        )
        if invitation is None:
            return None
        secret = new_secret()
        invitation.token_hash = hash_secret(secret)
        invitation.expires_at = datetime.now(UTC) + INVITATION_LIFETIME
        invitation.failed_attempts = 0
        invitation.sent_by_email = True
        link = f"{website}/invitation#{secret}"
    else:
        user = db.get(User, claim.user_id)
        if user is None or not user.is_active:
            return None
        if claim.kind is EmailKind.PASSWORD_RESET:
            secret = _new_account_link(db, user, LinkPurpose.PASSWORD_RESET, PASSWORD_LINK_LIFETIME)
            link = f"{website}/new-password#{secret}"
        elif claim.kind is EmailKind.CONFIRM_ADDRESS:
            if user.email_confirmed_at is not None:
                return None
            secret = _new_account_link(db, user, LinkPurpose.CONFIRM_ADDRESS, CONFIRM_LINK_LIFETIME)
            link = f"{website}/confirm-email#{secret}"
        elif claim.kind is EmailKind.PASSWORD_CHANGED:
            link = f"{website}/forgot-password"
        else:
            link = f"{website}/"

    words = text_for(claim.kind, organization.name if organization else None, claim.created_at)
    message = _envelope(email, words.subject)
    message.set_content(as_plain(words, link))
    message.add_alternative(as_html(words, link, color), subtype="html")
    db.commit()  # the link works from now on
    return message


def _new_account_link(db: Session, user: User, purpose: LinkPurpose, lifetime: timedelta) -> str:
    """Replaces an older link for the same purpose."""
    # One after the other, in case two of these emails are written at the same moment.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    link = db.scalar(
        select(AccountLink).where(AccountLink.user_id == user.id, AccountLink.purpose == purpose)
    ) or AccountLink(user_id=user.id, purpose=purpose)
    secret = new_secret()
    link.token_hash = hash_secret(secret)
    link.created_at = datetime.now(UTC)
    link.expires_at = link.created_at + lifetime
    db.add(link)
    return secret


def _envelope(email: Email, subject: str) -> EmailMessage:
    name, address = parseaddr(get_settings().email_from)
    message = EmailMessage()
    message["From"] = Address(name, addr_spec=address)
    try:
        message["To"] = Address(addr_spec=email.recipient)
    except (ValueError, HeaderParseError) as exc:
        raise MailerError("not_supported", try_again=False) from exc
    message["Subject"] = subject
    message["Date"] = format_datetime(datetime.now(UTC))
    # The same for every attempt, so that a mail program can notice if one arrives twice.
    message["Message-ID"] = f"<{email.id}@{address.rpartition('@')[2]}>"
    message["Auto-Submitted"] = "auto-generated"  # keeps away "I am on holiday" answers
    return message
