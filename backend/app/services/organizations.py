"""Organizations and their members.

Functions taking an `OrgContext` can only be called after the caller's membership was verified,
because verifying it is how an OrgContext is made. Queries filter by organization explicitly even
though RLS does so too: two independent layers must both fail before data can leak.

Who may manage whom: owners manage everyone; admins manage plain members only, and cannot hand
out a role as high as their own. An organization always keeps at least one owner.
"""

import re
import secrets
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.db.session import set_tenant_context
from app.models import AuditLog, Membership, MembershipStatus, Organization, Role, User
from app.security.dependencies import OrgContext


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


def create_organization(db: Session, user_id: uuid.UUID, name: str) -> tuple[Organization, Role]:
    """Create an organization and make its creator the owner, in one transaction."""
    organization = Organization(id=uuid.uuid4(), name=name, slug=_make_slug(name))
    # Safe without a membership check: this ID was generated just now, so nobody's data has it.
    set_tenant_context(db, user_id=user_id, organization_id=organization.id)
    context = OrgContext(organization.id, user_id, Role.OWNER)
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


def list_members(db: Session, context: OrgContext) -> list[tuple[Membership, str]]:
    rows = db.execute(
        select(Membership, User.email)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == context.organization_id)
        .order_by(User.email)
    )
    return [(membership, email) for membership, email in rows]


def _assert_can_manage(context: OrgContext, role: Role) -> None:
    if context.role is Role.OWNER:
        return
    if context.role.rank <= role.rank:
        raise ForbiddenError("insufficient_role", f"Only an owner can manage the {role} role.")


def _lock_member(db: Session, context: OrgContext, user_id: uuid.UUID) -> tuple[Membership, str]:
    # Lock the organization row first, so membership changes in one organization happen one at a
    # time. Without it, two owners could demote each other at the same moment and leave no owner.
    db.execute(
        select(Organization.id).where(Organization.id == context.organization_id).with_for_update()
    )
    row = db.execute(
        select(Membership, User.email)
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


def add_member(db: Session, context: OrgContext, email: str, role: Role) -> tuple[Membership, str]:
    _assert_can_manage(context, role)
    user = db.scalar(select(User).where(User.email == email.lower(), User.is_active))
    if user is None:
        raise NotFoundError("user_not_found", "No account uses this email. Ask them to register.")
    membership = Membership(organization_id=context.organization_id, user_id=user.id, role=role)
    db.add(membership)
    record_audit(db, context, f"member.added:{role}", "user", user.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("already_member", "This person is already a member.") from exc
    return membership, user.email


def change_member_role(
    db: Session, context: OrgContext, user_id: uuid.UUID, role: Role
) -> tuple[Membership, str]:
    membership, email = _lock_member(db, context, user_id)
    _assert_can_manage(context, membership.role)
    _assert_can_manage(context, role)
    if role is not membership.role:
        _assert_not_last_owner(db, context, membership)
        record_audit(db, context, f"member.role:{membership.role}>{role}", "user", user_id)
        membership.role = role
        db.commit()
    return membership, email


def remove_member(db: Session, context: OrgContext, user_id: uuid.UUID) -> None:
    """Remove a member. Anyone may remove themselves, i.e. leave the organization."""
    membership, _ = _lock_member(db, context, user_id)
    leaving = user_id == context.user_id
    if not leaving:
        if context.role is Role.MEMBER:
            raise ForbiddenError("insufficient_role", "This action requires the admin role.")
        _assert_can_manage(context, membership.role)
    _assert_not_last_owner(db, context, membership)
    record_audit(db, context, "member.left" if leaving else "member.removed", "user", user_id)
    db.delete(membership)
    db.commit()
