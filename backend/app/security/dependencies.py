"""Who is calling, and what may they do? Every protected endpoint goes through this file.

    Authorization header -> get_current_user -> get_org_context -> require_role(...)

`organization_id` in the URL only says which organization the caller WANTS. It becomes the tenant
context after their membership has been found in the database, never before.
"""

from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.security.utils import get_authorization_scheme_param
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.db.session import get_db, set_tenant_context
from app.models import Membership, MembershipStatus, Role, User
from app.security.tokens import read_access_token
from app.services.account_links import assert_confirmed
from app.services.rate_limits import RateLimiter, get_rate_limiter

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
RequestLimits = Annotated[RateLimiter, Depends(get_rate_limiter)]

_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")


def get_client_address(request: Request) -> str:
    """Where a request comes from, to limit those who are not signed in.

    Behind a proxy, this is the visitor only if uvicorn trusts the proxy: FORWARDED_ALLOW_IPS. Our
    code does not read X-Forwarded-For, because anybody can write anything into it.
    """
    host = request.client.host if request.client else "unknown"
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if isinstance(address, IPv6Address):
        # Every home gets at least 2^64 of these, which all begin with the same 64 bits.
        return f"{int(address) >> 64:x}/64"
    return str(address)


ClientAddress = Annotated[str, Depends(get_client_address)]


def _not_signed_in() -> UnauthorizedError:
    return UnauthorizedError("not_authenticated", "Sign in to continue.")


def check_access_token(settings: Settings, authorization: str | None) -> None:
    """Only whether we have signed this token, without the database. What the person may do is
    checked later, as for every request."""
    scheme, token = get_authorization_scheme_param(authorization)
    if scheme.lower() != "bearer" or not token:
        raise _not_signed_in()
    read_access_token(settings, token)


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
        raise _not_signed_in()
    user = db.get(User, read_access_token(settings, credentials.credentials))
    if user is None or not user.is_active:
        raise UnauthorizedError("invalid_token", "Your session is invalid or expired.")
    set_tenant_context(db, user_id=user.id, organization_id=None)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_confirmed_user(user: CurrentUser) -> User:
    """For what others notice: asking to join, and creating an organization that invites people."""
    assert_confirmed(user)
    return user


ConfirmedUser = Annotated[User, Depends(get_confirmed_user)]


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


EditorContext = Annotated[OrgContext, Depends(require_role(Role.EDITOR))]
AdminContext = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]
OwnerContext = Annotated[OrgContext, Depends(require_role(Role.OWNER))]
