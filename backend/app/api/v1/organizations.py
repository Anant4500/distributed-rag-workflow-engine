"""Organizations and membership management.

The dependency in each signature is the access rule: `CurrentUser` = signed in, `MemberContext` =
active member of this organization, `AdminContext` = admin or owner, `OwnerContext` = owner.
"""

from uuid import UUID

from fastapi import APIRouter, status

from app.models import Membership, Organization, Role, User
from app.schemas.organizations import (
    MemberResponse,
    MemberRoleUpdate,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
)
from app.security.dependencies import (
    AdminContext,
    ConfirmedUser,
    CurrentUser,
    DbSession,
    MemberContext,
    OwnerContext,
    RequestLimits,
)
from app.services import organizations as service

router = APIRouter(prefix="/organizations", tags=["organizations"])


def organization_response(organization: Organization, role: Role) -> OrganizationResponse:
    return OrganizationResponse(
        id=organization.id,
        name=organization.name,
        slug=organization.slug,
        color=organization.color,
        created_at=organization.created_at,
        my_role=role,
    )


def _member(membership: Membership, user: User) -> MemberResponse:
    return MemberResponse(
        user_id=membership.user_id,
        name=user.name,
        email=user.email,
        role=membership.role,
        status=membership.status,
        created_at=membership.created_at,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    body: OrganizationCreate, user: ConfirmedUser, db: DbSession, limits: RequestLimits
) -> OrganizationResponse:
    """Create an organization. The creator becomes its owner."""
    limits.new_organization(user.id)
    return organization_response(*service.create_organization(db, user.id, body.name))


@router.get("")
def list_organizations(user: CurrentUser, db: DbSession) -> list[OrganizationResponse]:
    """Organizations the signed-in user belongs to."""
    return [organization_response(*row) for row in service.list_organizations(db, user.id)]


@router.get("/{organization_id}")
def read_organization(context: MemberContext, db: DbSession) -> OrganizationResponse:
    return organization_response(service.get_organization(db, context), context.role)


@router.patch("/{organization_id}")
def update_organization(
    body: OrganizationUpdate, context: OwnerContext, db: DbSession
) -> OrganizationResponse:
    """Change its color, which everybody in it sees."""
    return organization_response(service.change_color(db, context, body.color), context.role)


@router.get("/{organization_id}/members")
def list_members(context: MemberContext, db: DbSession) -> list[MemberResponse]:
    return [_member(*row) for row in service.list_members(db, context)]


@router.patch("/{organization_id}/members/{user_id}")
def change_member_role(
    user_id: UUID, body: MemberRoleUpdate, context: AdminContext, db: DbSession
) -> MemberResponse:
    return _member(*service.change_member_role(db, context, user_id, body.role))


@router.delete("/{organization_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: UUID, context: MemberContext, db: DbSession) -> None:
    """Remove a member (admins and owners), or leave the organization yourself (anyone)."""
    service.remove_member(db, context, user_id)
