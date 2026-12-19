"""Who is calling, and what may they do? Every protected endpoint goes through this file.

    Authorization header -> get_current_user -> get_org_context -> require_role(...)

`organization_id` in the URL only says which organization the caller WANTS. It becomes the tenant
context after their membership has been found in the database, never before.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.db.session import get_db, set_tenant_context
from app.models import Membership, MembershipStatus, Role, User
from app.security.tokens import read_access_token

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]

_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")


@dataclass(frozen=True)
class OrgContext:
    """Proof that `user_id` is an active member of `organization_id`, with their role."""

    organization_id: UUID
    user_id: UUID
    role: Role


def get_current_user(
    db: DbSession,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise UnauthorizedError("not_authenticated", "Sign in to continue.")
    user = db.get(User, read_access_token(settings, credentials.credentials))
    if user is None or not user.is_active:
        raise UnauthorizedError("invalid_token", "Your session is invalid or expired.")
    set_tenant_context(db, user_id=user.id, organization_id=None)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_org_context(organization_id: UUID, user: CurrentUser, db: DbSession) -> OrgContext:
    role = db.scalar(
        select(Membership.role).where(
            Membership.organization_id == organization_id,
            Membership.user_id == user.id,
            Membership.status == MembershipStatus.ACTIVE,
        )
    )
    if role is None:
        # 404, not 403: an outsider should not even learn that this organization exists.
        raise NotFoundError("organization_not_found", "Organization not found.")
    set_tenant_context(db, user_id=user.id, organization_id=organization_id)
    return OrgContext(organization_id=organization_id, user_id=user.id, role=role)


MemberContext = Annotated[OrgContext, Depends(get_org_context)]


def require_role(minimum: Role) -> Callable[[OrgContext], OrgContext]:
    """Dependency factory: allow only members whose role is at least `minimum`."""

    def check(context: MemberContext) -> OrgContext:
        if context.role.rank < minimum.rank:
            raise ForbiddenError("insufficient_role", f"This action requires the {minimum} role.")
        return context

    return check


AdminContext = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]
