"""Organizations and their members.

Functions taking an `OrgContext` can only be called after the caller's membership was verified,
because verifying it is how an OrgContext is made. Queries filter by organization explicitly even
though RLS does so too: two independent layers must both fail before data can leak.

How people become members is in joining.py.

Who may manage whom: owners manage everyone. Admins let people in as members and remove those below
them, but only an owner decides who is more than a member. An organization always keeps at least one
owner.
"""

import re
import secrets
import uuid
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.db.session import set_tenant_context
from app.models import (
    AuditLog,
    Color,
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
from app.services.join_codes import new_join_code


def record_audit(
    db: Session, context: OrgContext, action: str, resource_type: str, resource_id: object
) -> None:
    """Add an audit entry to the current transaction, so action and entry commit together."""
    db.add(
        AuditLog(
            organization_id=context.organization_id,
            actor_id=context.user_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id),
        )
    )


def _make_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:100] or "org"
    # A random suffix avoids collisions. RLS hides other tenants, so we cannot look for them.
    return f"{base}-{secrets.token_hex(4)}"


def _choose_color(db: Session, user_id: uuid.UUID) -> Color:
    """The color that this person sees least so far, so that they can tell organizations apart."""
    used = Counter(organization.color for organization, _role in list_organizations(db, user_id))
    return min(Color, key=lambda color: used[color])  # the first one, if there are several


def create_organization(db: Session, user_id: uuid.UUID, name: str) -> tuple[Organization, Role]:
    """Create an organization and make its creator the owner, in one transaction."""
    organization_id = uuid.uuid4()
    # Safe without a membership check: this ID was generated just now, so nobody's data has it.
    set_tenant_context(db, user_id=user_id, organization_id=organization_id)
    context = OrgContext(organization_id, user_id, Role.OWNER)
    organization = Organization(
        id=organization_id,
        name=name,
        slug=_make_slug(name),
        color=_choose_color(db, user_id),
        join_code=new_join_code(name),
    )
    db.add(organization)
    db.flush()
    db.add(Membership(organization_id=organization.id, user_id=user_id, role=Role.OWNER))
    record_audit(db, context, "organization.created", "organization", organization.id)
    db.commit()
    return organization, Role.OWNER


def list_organizations(db: Session, user_id: uuid.UUID) -> list[tuple[Organization, Role]]:
    rows = db.execute(
        select(Organization, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user_id, Membership.status == MembershipStatus.ACTIVE)
        .order_by(Organization.name, Organization.id)
    )
    return [(organization, role) for organization, role in rows]


def get_organization(db: Session, context: OrgContext) -> Organization:
    organization = db.get(Organization, context.organization_id)
    if organization is None:
        raise NotFoundError("organization_not_found", "Organization not found.")
    return organization


def change_color(db: Session, context: OrgContext, color: Color) -> Organization:
    organization = get_organization(db, context)
    if organization.color != color:
        organization.color = color
        record_audit(db, context, "organization.color_changed", "organization", organization.id)
        db.commit()
    return organization


def list_members(db: Session, context: OrgContext) -> list[tuple[Membership, User]]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == context.organization_id)
        .order_by(User.email)
    )
    return [(membership, user) for membership, user in rows]


def assert_can_remove(context: OrgContext, role: Role) -> None:
    """Whether somebody may remove a person with this role: admins those below them."""
    if context.role.rank < Role.ADMIN.rank:
        raise ForbiddenError("insufficient_role", "This action requires the admin role.")
    if context.role is not Role.OWNER and context.role.rank <= role.rank:
        raise ForbiddenError("insufficient_role", f"Only an owner can remove an {role}.")


def assert_can_give(context: OrgContext, role: Role) -> None:
    """Whether somebody may give this role to a person, or take it away.

    Admins let people in, but only as ordinary members. Who may do more is for an owner to decide.
    """
    if context.role is Role.OWNER:
        return
    if context.role is not Role.ADMIN or role is not Role.MEMBER:
        raise ForbiddenError("insufficient_role", f"Only an owner can decide who is an {role}.")


def may_give(context: OrgContext, role: Role) -> bool:
    try:
        assert_can_give(context, role)
    except ForbiddenError:
        return False
    return True


def lock_organization(db: Session, organization_id: uuid.UUID) -> None:
    """Changes to who belongs to one organization happen one at a time.

    Without this, two owners could demote each other at the same moment and leave no owner. Call it
    before locking anything else of the organization.
    """
    db.execute(select(Organization.id).where(Organization.id == organization_id).with_for_update())


def _lock_member(db: Session, context: OrgContext, user_id: uuid.UUID) -> tuple[Membership, User]:
    lock_organization(db, context.organization_id)
    row = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == context.organization_id, Membership.user_id == user_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise NotFoundError("member_not_found", "Member not found.")
    return row[0], row[1]


def _assert_not_last_owner(db: Session, context: OrgContext, membership: Membership) -> None:
    if membership.role is not Role.OWNER:
        return
    other_owners = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(
            Membership.organization_id == context.organization_id,
            Membership.role == Role.OWNER,
            Membership.status == MembershipStatus.ACTIVE,
            Membership.user_id != membership.user_id,
        )
    )
    if not other_owners:
        raise ConflictError("last_owner", "An organization must keep at least one owner.")


def admit(db: Session, context: OrgContext, user: User, role: Role) -> Membership:
    """Make somebody a member, in the caller's transaction. The caller has checked that they may be.

    Everything that was still open for this person is closed, so that no link or request is left.
    """
    is_member = select(Membership.id).where(
        Membership.organization_id == context.organization_id, Membership.user_id == user.id
    )
    if db.scalar(is_member):
        raise ConflictError("already_member", "This person is already a member.")
    membership = Membership(organization_id=context.organization_id, user_id=user.id, role=role)
    db.add(membership)
    db.execute(
        delete(Invitation).where(
            Invitation.organization_id == context.organization_id, Invitation.email == user.email
        )
    )
    db.execute(
        update(JoinRequest)
        .where(
            JoinRequest.organization_id == context.organization_id,
            JoinRequest.user_id == user.id,
            JoinRequest.status == JoinRequestStatus.WAITING,
        )
        .values(
            status=JoinRequestStatus.ACCEPTED,
            decided_by=context.user_id,
            decided_at=datetime.now(UTC),
        )
    )
    return membership


def _cancel_invitations_by(
    db: Session, context: OrgContext, user_id: uuid.UUID, role: Role | None
) -> None:
    """Cancel the open invitations that somebody made but could not make any more. `role` is their
    new one, or None if they are no longer a member.

    Otherwise a removed admin could come back with a link that they made for themselves before.
    """
    if role is Role.OWNER:
        return
    still_allowed = [Role.MEMBER] if role is Role.ADMIN else []
    canceled = db.scalars(
        delete(Invitation)
        .where(
            Invitation.organization_id == context.organization_id,
            Invitation.invited_by == user_id,
            Invitation.role.not_in(still_allowed),
        )
        .returning(Invitation.id)
    )
    for invitation_id in canceled:
        record_audit(db, context, "invitation.canceled", "invitation", invitation_id)


def change_member_role(
    db: Session, context: OrgContext, user_id: uuid.UUID, role: Role
) -> tuple[Membership, User]:
    membership, user = _lock_member(db, context, user_id)
    assert_can_give(context, membership.role)
    assert_can_give(context, role)
    if role is not membership.role:
        _assert_not_last_owner(db, context, membership)
        record_audit(db, context, f"member.role:{membership.role}>{role}", "user", user_id)
        membership.role = role
        _cancel_invitations_by(db, context, user_id, role)
        db.commit()
    return membership, user


def remove_member(db: Session, context: OrgContext, user_id: uuid.UUID) -> None:
    """Remove a member. Anyone may remove themselves, i.e. leave the organization."""
    membership, _ = _lock_member(db, context, user_id)
    leaving = user_id == context.user_id
    if not leaving:
        assert_can_remove(context, membership.role)
    _assert_not_last_owner(db, context, membership)
    record_audit(db, context, "member.left" if leaving else "member.removed", "user", user_id)
    db.delete(membership)
    _cancel_invitations_by(db, context, user_id, None)
    db.commit()
