"""How people join an organization: with an invitation, or by asking. See docs/login-system.md.

Somebody who joins is not a member yet, so there is no `OrgContext` that proves anything. What they
have to show instead is the secret of a personal link, or the organization's ID. Only after that is
the tenant context set, and only for the one organization that it belongs to.
"""

import hmac
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import validate_email
from pydantic_core import PydanticCustomError
from sqlalchemy import and_, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
)
from app.db.session import set_tenant_context
from app.models import (
    Color,
    Email,
    EmailKind,
    EmailStatus,
    Invitation,
    JoinRequest,
    JoinRequestStatus,
    Membership,
    MembershipStatus,
    Organization,
    Role,
    User,
)
from app.security.dependencies import OrgContext
from app.security.passwords import hash_password
from app.security.tokens import hash_secret, new_secret
from app.services.account_links import assert_can_send, assert_confirmed
from app.services.emails import INVITATION_LIFETIME, left_today, queue_email, send_soon
from app.services.join_codes import new_join_code, read_join_code
from app.services.organizations import (
    admit,
    assert_can_manage,
    get_organization,
    lock_organization,
    may_manage,
    record_audit,
)

logger = logging.getLogger(__name__)

MAX_WRONG_CODES = 5  # then the link is locked
MAX_OPEN_INVITATIONS = 1000  # per organization
PAUSE_AFTER_REJECTION = timedelta(days=1)


# --- The organization's ID ------------------------------------------------------------------------


def replace_join_code(db: Session, context: OrgContext) -> Organization:
    """The old ID stops working at once. Members notice nothing."""
    lock_organization(db, context.organization_id)
    organization = get_organization(db, context)
    organization.join_code = new_join_code(organization.name)
    record_audit(db, context, "organization.code_replaced", "organization", organization.id)
    db.commit()
    return organization


def allow_joining_by_code(db: Session, context: OrgContext, allowed: bool) -> Organization:
    """If not allowed, only invitations work. They need the ID as well."""
    lock_organization(db, context.organization_id)
    organization = get_organization(db, context)
    if organization.join_by_code != allowed:
        organization.join_by_code = allowed
        action = "organization.joining_opened" if allowed else "organization.joining_closed"
        record_audit(db, context, action, "organization", organization.id)
        db.commit()
    return organization


# --- Invitations: for owners and admins -----------------------------------------------------------


@dataclass(frozen=True)
class Invited:
    """What happened to one address. The secret is known only now: just its hash is stored."""

    email: str
    result: Literal["invited", "already_member", "already_invited", "not_an_email"]
    secret: str | None = None
    sent_by_email: bool = False  # then there is no secret: only the mailbox gets the link


def _read_email(typed: str) -> str | None:
    """Also understands "Alice Smith <alice@example.com>", as mail programs copy it."""
    try:
        return validate_email(typed.strip())[1].lower()
    except PydanticCustomError:
        return None


def _new_link(db: Session, invitation: Invitation, context: OrgContext) -> str:
    """Give an invitation a new link. The old one stops working, and an email that is still waiting
    is not sent any more."""
    secret = new_secret()
    invitation.token_hash = hash_secret(secret)
    invitation.sent_by_email = False
    invitation.expires_at = datetime.now(UTC) + INVITATION_LIFETIME
    invitation.failed_attempts = 0
    invitation.invited_by = context.user_id
    db.execute(
        update(Email)
        .where(
            Email.organization_id == context.organization_id, Email.invitation_id == invitation.id
        )
        .values(invitation_id=None)
    )
    return secret


def _assert_may_send(db: Session, context: OrgContext) -> None:
    assert_can_send()
    # Otherwise somebody with an invented address could write to strangers in the name of the app.
    assert_confirmed(db.get_one(User, context.user_id))


def _queue_link(db: Session, context: OrgContext, invitation: Invitation) -> Email | None:
    """The worker makes the link that works. Until then, the invitation has one nobody knows."""
    return queue_email(
        db,
        EmailKind.INVITATION,
        invitation.email,
        organization_id=context.organization_id,
        invitation_id=invitation.id,
    )


def invite(
    db: Session, context: OrgContext, typed: list[str], role: Role, *, by_email: bool = False
) -> list[Invited]:
    """Invite many people at once. Each address gets its own result, so that one typing mistake does
    not stop the others.

    `by_email`: the app sends the links itself, as long as the organization may send emails today.
    The other people get a link to copy.
    """
    assert_can_manage(context, role)
    if by_email:
        _assert_may_send(db, context)
    # One after the other, so that two admins cannot invite the same person at the same moment.
    lock_organization(db, context.organization_id)
    may_send = left_today(db, context.organization_id) if by_email else 0
    entries = dict.fromkeys(entry.strip() for entry in typed)
    addresses = {entry: _read_email(entry) for entry in entries if entry}
    wanted = {email for email in addresses.values() if email}
    members = set(
        db.scalars(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.organization_id == context.organization_id, User.email.in_(wanted))
        )
    )
    invited = {
        invitation.email: invitation
        for invitation in db.scalars(
            select(Invitation).where(
                Invitation.organization_id == context.organization_id, Invitation.email.in_(wanted)
            )
        )
    }
    open_now = db.scalar(
        select(func.count()).where(Invitation.organization_id == context.organization_id)
    )
    if (open_now or 0) + len(wanted - members - invited.keys()) > MAX_OPEN_INVITATIONS:
        raise ConflictError(
            "too_many_invitations",
            f"An organization can have at most {MAX_OPEN_INVITATIONS} open invitations.",
        )

    results: dict[str, Invited] = {}
    to_send: list[Invitation] = []
    for entry, email in addresses.items():
        if email is None:
            results[entry] = Invited(entry, "not_an_email")
        elif email in members:
            results[email] = Invited(email, "already_member")
        elif email not in results:
            existing = invited.get(email)
            if existing and not may_manage(context, existing.role):
                # An admin must not replace the invitation of another admin.
                results[email] = Invited(email, "already_invited")
                continue
            invitation, secret = _invite_one(db, context, email, role, existing)
            if len(to_send) < may_send:
                to_send.append(invitation)
                results[email] = Invited(email, "invited", sent_by_email=True)
            else:
                results[email] = Invited(email, "invited", secret)
    db.flush()  # the invitations first: their emails refer to them
    queued = [_queue_link(db, context, invitation) for invitation in to_send]
    db.commit()
    send_soon(*queued)
    return list(results.values())


def _invite_one(
    db: Session, context: OrgContext, email: str, role: Role, existing: Invitation | None
) -> tuple[Invitation, str]:
    invitation = existing or Invitation(
        id=uuid.uuid4(), organization_id=context.organization_id, email=email
    )
    invitation.role = role
    secret = _new_link(db, invitation, context)
    db.add(invitation)
    record_audit(db, context, f"invitation.created:{role}", "invitation", invitation.id)
    return invitation, secret


def list_invitations(
    db: Session, context: OrgContext
) -> list[tuple[Invitation, str | None, EmailStatus | None]]:
    """The open ones, newest first, with the email address of the person who invited, and what
    became of the email with the link. None if somebody copied the link."""
    rows = db.execute(
        select(Invitation, User.email, Email.status)
        .outerjoin(User, User.id == Invitation.invited_by)
        # At most one, because a new link takes the older ones off (see _new_link).
        .outerjoin(
            Email,
            and_(
                Email.invitation_id == Invitation.id,
                Email.organization_id == context.organization_id,
            ),
        )
        .where(Invitation.organization_id == context.organization_id)
        .order_by(Invitation.created_at.desc(), Invitation.email)
    )
    return [(invitation, email, status) for invitation, email, status in rows]


def state(invitation: Invitation) -> Literal["open", "expired", "locked"]:
    if invitation.failed_attempts >= MAX_WRONG_CODES:
        return "locked"
    return "open" if invitation.expires_at > datetime.now(UTC) else "expired"


def _get_invitation(db: Session, context: OrgContext, invitation_id: uuid.UUID) -> Invitation:
    # The organization first, as in `_open` and in the worker that sends the links.
    lock_organization(db, context.organization_id)
    invitation = db.scalar(
        select(Invitation)
        .where(
            Invitation.organization_id == context.organization_id, Invitation.id == invitation_id
        )
        .with_for_update()
    )
    if invitation is None:
        raise NotFoundError("invitation_not_found", "This invitation does not exist any more.")
    # As strict as inviting: otherwise an admin could take the link of an invitation for admins.
    assert_can_manage(context, invitation.role)
    return invitation


def renew_invitation(db: Session, context: OrgContext, invitation_id: uuid.UUID) -> Invited:
    """A new link for one that was lost, has expired or is locked."""
    invitation = _get_invitation(db, context, invitation_id)
    secret = _new_link(db, invitation, context)
    record_audit(db, context, "invitation.renewed", "invitation", invitation.id)
    db.commit()
    return Invited(invitation.email, "invited", secret)


def send_invitation(db: Session, context: OrgContext, invitation_id: uuid.UUID) -> Invited:
    """The same, but the app sends the new link."""
    _assert_may_send(db, context)
    invitation = _get_invitation(db, context, invitation_id)
    if not left_today(db, context.organization_id):
        raise ConflictError(
            "too_many_emails",
            "Your organization cannot send more emails today. Please copy a new link instead.",
        )
    _new_link(db, invitation, context)
    record_audit(db, context, "invitation.renewed", "invitation", invitation.id)
    queued = _queue_link(db, context, invitation)
    db.commit()
    send_soon(queued)
    return Invited(invitation.email, "invited", sent_by_email=True)


def cancel_invitation(db: Session, context: OrgContext, invitation_id: uuid.UUID) -> None:
    invitation = _get_invitation(db, context, invitation_id)
    record_audit(db, context, "invitation.canceled", "invitation", invitation.id)
    db.delete(invitation)
    db.commit()


# --- Invitations: for the person who was invited --------------------------------------------------


@dataclass(frozen=True)
class OpenInvitation:
    invitation: Invitation
    organization: Organization


def _open(
    db: Session, secret: str, *, user_id: uuid.UUID | None = None, lock: bool = True
) -> OpenInvitation:
    """Find the invitation of a link. `lock` keeps everybody else from using or changing it."""
    unknown = NotFoundError(
        "invitation_not_found",
        "This link does not work. It may have been used, replaced or canceled. Please ask for a "
        "new one.",
    )
    row = db.execute(
        text("SELECT organization_id, invitation_id FROM app_find_invitation(:hash)"),
        {"hash": hash_secret(secret)},
    ).one_or_none()
    if row is None:
        raise unknown
    # The link is the proof: its secret has 256 random bits, and belongs to this organization only.
    set_tenant_context(db, user_id=user_id, organization_id=row.organization_id)
    if lock:
        # Always the organization first, then its invitations. In another order, two requests could
        # wait for each other forever.
        lock_organization(db, row.organization_id)
    query = select(Invitation).where(
        Invitation.organization_id == row.organization_id,
        Invitation.id == row.invitation_id,
        Invitation.token_hash == hash_secret(secret),
    )
    invitation = db.scalar(query.with_for_update() if lock else query)
    organization = db.get(Organization, row.organization_id)
    if invitation is None or organization is None:
        raise unknown  # used or replaced a moment ago
    if state(invitation) == "locked":
        raise _locked()
    if state(invitation) == "expired":
        raise ConflictError(
            "invitation_expired", "This link has expired. Please ask for a new one."
        )
    return OpenInvitation(invitation, organization)


def _locked() -> AppError:
    return ConflictError(
        "invitation_locked",
        f"This link is locked, because a wrong organization ID was entered {MAX_WRONG_CODES} "
        "times. Please ask for a new one.",
    )


def look_up_invitation(db: Session, secret: str) -> tuple[OpenInvitation, bool]:
    """What the page of a link shows, and whether there is an account for this address already."""
    found = _open(db, secret, lock=False)
    has_account = db.scalar(select(User.id).where(User.email == found.invitation.email)) is not None
    return found, has_account


def _check_code(db: Session, found: OpenInvitation, typed: str) -> None:
    """The second proof, next to the link. A wrong one is counted, whatever happens afterwards."""
    if hmac.compare_digest(read_join_code(typed) or "", found.organization.join_code):
        return
    found.invitation.failed_attempts += 1
    left = MAX_WRONG_CODES - found.invitation.failed_attempts
    db.commit()
    logger.warning(
        "wrong organization ID for an invitation", extra={"invitation_id": found.invitation.id}
    )
    if left <= 0:
        raise _locked()
    tries = "1 try" if left == 1 else f"{left} tries"
    raise UnprocessableError(
        "wrong_organization_code", f"This organization ID is not right. You have {tries} left."
    )


def _accept(
    db: Session, found: OpenInvitation, user: User, *, is_new: bool = False
) -> Organization:
    organization, invitation = found.organization, found.invitation
    set_tenant_context(db, user_id=user.id, organization_id=organization.id)
    queued = None
    if invitation.sent_by_email:
        # Only their mailbox got this link, so nothing is left to confirm.
        user.email_confirmed_at = user.email_confirmed_at or datetime.now(UTC)
    elif is_new:
        queued = queue_email(db, EmailKind.CONFIRM_ADDRESS, user.email, user_id=user.id)
    context = OrgContext(organization.id, user.id, invitation.role)
    record_audit(db, context, f"invitation.accepted:{invitation.role}", "invitation", invitation.id)
    admit(db, context, user, invitation.role)  # also deletes the invitation
    db.commit()
    send_soon(queued)
    return organization


def register_with_invitation(
    db: Session, secret: str, typed_code: str, name: str, password: str
) -> User:
    """Create the account of an invited person, who is a member at once. All of it, or nothing."""
    found = _open(db, secret)
    _check_code(db, found, typed_code)
    # The address comes from the invitation, never from the person.
    user = User(
        id=uuid.uuid4(),
        email=found.invitation.email,
        name=name,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "email_taken", "There is an account with this email already. Please sign in first."
        ) from exc
    _accept(db, found, user, is_new=True)
    logger.info("user registered with an invitation", extra={"user_id": user.id})
    return user


def accept_invitation(
    db: Session, user: User, secret: str, typed_code: str
) -> tuple[Organization, Role]:
    """For somebody who has an account already, for example from another organization."""
    found = _open(db, secret, user_id=user.id)
    if found.invitation.email != user.email:
        # Not counted as a wrong try: with the right account, the link must still work.
        raise ForbiddenError(
            "wrong_account",
            f"This link is for {found.invitation.email}. Please sign in with that account.",
        )
    _check_code(db, found, typed_code)
    role = found.invitation.role
    return _accept(db, found, user), role


# --- Asking to join -------------------------------------------------------------------------------


@dataclass(frozen=True)
class MyRequest:
    id: uuid.UUID
    organization_name: str
    organization_color: Color
    status: JoinRequestStatus
    created_at: datetime


def request_to_join(db: Session, user: User, typed_code: str) -> MyRequest:
    code = read_join_code(typed_code)
    organization_id = code and db.scalar(
        text("SELECT app_find_organization(:code)"), {"code": code}
    )
    if not organization_id:
        # One answer for both, so that nobody learns which IDs exist.
        raise NotFoundError(
            "wrong_organization_code",
            "This organization ID does not exist, or the organization accepts only people with an "
            "invitation.",
        )
    # Whoever knows the ID may do exactly one thing with this context: add their own request.
    set_tenant_context(db, user_id=user.id, organization_id=organization_id)
    membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id, Membership.user_id == user.id
        )
    )
    if membership:
        raise _already_member(membership)
    was_rejected = db.scalar(
        select(JoinRequest.id).where(
            JoinRequest.organization_id == organization_id,
            JoinRequest.user_id == user.id,
            JoinRequest.status == JoinRequestStatus.REJECTED,
            JoinRequest.decided_at > datetime.now(UTC) - PAUSE_AFTER_REJECTION,
        )
    )
    if was_rejected:
        raise ConflictError(
            "recently_rejected",
            "Your request was rejected. You can ask again one day after that.",
        )
    organization = db.get_one(Organization, organization_id)
    request = JoinRequest(id=uuid.uuid4(), organization_id=organization_id, user_id=user.id)
    db.add(request)
    context = OrgContext(organization_id, user.id, Role.MEMBER)
    record_audit(db, context, "join_request.created", "join_request", request.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_join_requests_waiting" not in str(exc.orig):
            raise
        raise ConflictError(
            "already_requested", "You have asked already. Please wait for the decision."
        ) from exc
    db.refresh(request)
    return MyRequest(
        request.id, organization.name, organization.color, request.status, request.created_at
    )


def _already_member(membership: Membership) -> AppError:
    if membership.status == MembershipStatus.SUSPENDED:
        return ConflictError(
            "membership_suspended",
            "Your access to this organization is suspended. Please ask an owner or admin.",
        )
    return ConflictError("already_member", "You are a member of this organization already.")


def my_requests(db: Session) -> list[MyRequest]:
    """The current user's own requests that are waiting or were rejected. The database function
    knows who that is from the session, not from an argument."""
    rows = db.execute(text("SELECT * FROM app_my_join_requests()"))
    return [
        MyRequest(
            row.id,
            row.organization_name,
            Color(row.organization_color),
            JoinRequestStatus(row.status),
            row.created_at,
        )
        for row in rows
    ]


def take_back_request(db: Session, user: User, request_id: uuid.UUID) -> None:
    result = db.execute(
        delete(JoinRequest).where(
            JoinRequest.id == request_id,
            JoinRequest.user_id == user.id,
            JoinRequest.status == JoinRequestStatus.WAITING,
        )
    )
    db.commit()
    if not result.rowcount:
        raise NotFoundError("join_request_not_found", "This request is not waiting any more.")


def list_requests(db: Session, context: OrgContext) -> list[tuple[JoinRequest, User]]:
    """Who is waiting, the longest first."""
    rows = db.execute(
        select(JoinRequest, User)
        .join(User, User.id == JoinRequest.user_id)
        .where(
            JoinRequest.organization_id == context.organization_id,
            JoinRequest.status == JoinRequestStatus.WAITING,
        )
        .order_by(JoinRequest.created_at, JoinRequest.id)
    )
    return [(request, user) for request, user in rows]


def decide(db: Session, context: OrgContext, request_ids: list[uuid.UUID], accept: bool) -> int:
    """Accept or reject many requests at once. Returns how many were decided now.

    Those that somebody else has decided, or that were taken back, are left alone.
    """
    assert_can_manage(context, Role.MEMBER)
    lock_organization(db, context.organization_id)
    waiting = db.execute(
        select(JoinRequest, User)
        .join(User, User.id == JoinRequest.user_id)
        .where(
            JoinRequest.organization_id == context.organization_id,
            JoinRequest.id.in_(request_ids),
            JoinRequest.status == JoinRequestStatus.WAITING,
        )
        .with_for_update(of=JoinRequest)
    ).all()
    kind = EmailKind.REQUEST_ACCEPTED if accept else EmailKind.REQUEST_REJECTED
    may_send = left_today(db, context.organization_id)
    queued = []
    for request, user in waiting:
        request.status = JoinRequestStatus.ACCEPTED if accept else JoinRequestStatus.REJECTED
        request.decided_by = context.user_id
        request.decided_at = datetime.now(UTC)
        record_audit(db, context, f"join_request.{request.status}", "user", user.id)
        if accept:
            # Whoever joins by ID starts as an ordinary member.
            admit(db, context, user, Role.MEMBER)
        if user.email_confirmed_at is not None and len(queued) < may_send:
            queued.append(
                queue_email(
                    db,
                    kind,
                    user.email,
                    user_id=user.id,
                    organization_id=context.organization_id,
                )
            )
    db.commit()
    send_soon(*queued)
    return len(waiting)
