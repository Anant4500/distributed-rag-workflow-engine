"""How people join an organization. See docs/login-system.md.

Secrets are always in the body of a request, never in its address: addresses end up in logs.
"""

from uuid import UUID

from fastapi import APIRouter, Response, status

from app.api.v1.auth import session_response
from app.models import Organization, Role
from app.schemas.auth import SessionResponse
from app.schemas.joining import (
    Decision,
    DecisionResponse,
    InvitationAccept,
    InvitationCreate,
    InvitationLookUp,
    InvitationPreview,
    InvitationRegister,
    InvitationResponse,
    InvitedResponse,
    JoiningResponse,
    JoiningUpdate,
    JoinRequestCreate,
    JoinRequestResponse,
    WaitingResponse,
)
from app.schemas.organizations import OrganizationResponse
from app.security.dependencies import (
    AdminContext,
    AppSettings,
    ClientAddress,
    ConfirmedUser,
    CurrentUser,
    DbSession,
    OwnerContext,
    RequestLimits,
)
from app.services import auth as auth_service
from app.services import joining as service
from app.services.emails import can_send
from app.services.organizations import get_organization, may_manage

router = APIRouter(tags=["joining"])
ORGANIZATION = "/organizations/{organization_id}"


# --- For people who join --------------------------------------------------------------------------


@router.post("/invitations/look-up")
def look_up_invitation(
    body: InvitationLookUp, db: DbSession, limits: RequestLimits, address: ClientAddress
) -> InvitationPreview:
    """What an invitation link is for. Needs no account."""
    limits.invitation_link(address)
    found, has_account = service.look_up_invitation(db, body.secret)
    return InvitationPreview(
        organization_name=found.organization.name,
        organization_color=found.organization.color,
        email=found.invitation.email,
        role=found.invitation.role,
        has_account=has_account,
        expires_at=found.invitation.expires_at,
    )


@router.post("/invitations/register", status_code=status.HTTP_201_CREATED)
def register_with_invitation(
    body: InvitationRegister,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limits: RequestLimits,
    address: ClientAddress,
) -> SessionResponse:
    """Create an account with an invitation link and the organization ID. You are in at once."""
    limits.invitation_link(address)
    user = service.register_with_invitation(
        db, body.secret, body.organization_code, body.name, body.password
    )
    return session_response(
        response, settings, user, auth_service.start_session(db, settings, user)
    )


@router.post("/invitations/accept", status_code=status.HTTP_201_CREATED)
def accept_invitation(
    body: InvitationAccept,
    user: CurrentUser,
    db: DbSession,
    limits: RequestLimits,
    address: ClientAddress,
) -> OrganizationResponse:
    """Use an invitation link with the account that you have already."""
    limits.invitation_link(address)
    organization, role = service.accept_invitation(db, user, body.secret, body.organization_code)
    return OrganizationResponse(
        id=organization.id,
        name=organization.name,
        slug=organization.slug,
        color=organization.color,
        created_at=organization.created_at,
        my_role=role,
    )


@router.post("/join-requests", status_code=status.HTTP_201_CREATED)
def request_to_join(
    body: JoinRequestCreate,
    user: ConfirmedUser,
    db: DbSession,
    limits: RequestLimits,
    address: ClientAddress,
) -> JoinRequestResponse:
    """Ask to join an organization by its ID. An owner or admin decides."""
    limits.join_request(user.id, address)
    return JoinRequestResponse(**vars(service.request_to_join(db, user, body.organization_code)))


@router.get("/join-requests")
def list_my_requests(_user: CurrentUser, db: DbSession) -> list[JoinRequestResponse]:
    """Your own requests that are waiting, or were rejected in the last 30 days."""
    return [JoinRequestResponse(**vars(request)) for request in service.my_requests(db)]


@router.delete("/join-requests/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def take_back_request(request_id: UUID, user: CurrentUser, db: DbSession) -> None:
    service.take_back_request(db, user, request_id)


# --- For owners and admins ------------------------------------------------------------------------


def _joining(organization: Organization) -> JoiningResponse:
    return JoiningResponse(
        organization_code=organization.join_code,
        is_open=organization.join_by_code,
        can_send_emails=can_send(),
    )


@router.get(f"{ORGANIZATION}/joining")
def read_joining(context: AdminContext, db: DbSession) -> JoiningResponse:
    """The organization ID, and whether people may ask to join with it."""
    return _joining(get_organization(db, context))


@router.patch(f"{ORGANIZATION}/joining")
def update_joining(body: JoiningUpdate, context: OwnerContext, db: DbSession) -> JoiningResponse:
    """If it is not open, only invitations work."""
    return _joining(service.allow_joining_by_code(db, context, body.is_open))


@router.post(f"{ORGANIZATION}/joining/new-code")
def replace_code(context: OwnerContext, db: DbSession) -> JoiningResponse:
    """Replace the organization ID. The old one stops working at once."""
    return _joining(service.replace_join_code(db, context))


@router.get(f"{ORGANIZATION}/invitations")
def list_invitations(context: AdminContext, db: DbSession) -> list[InvitationResponse]:
    return [
        InvitationResponse(
            id=invitation.id,
            email=invitation.email,
            role=invitation.role,
            state=service.state(invitation),
            invited_by_email=invited_by,
            email_status=email_status,
            can_manage=may_manage(context, invitation.role),
            expires_at=invitation.expires_at,
            created_at=invitation.created_at,
        )
        for invitation, invited_by, email_status in service.list_invitations(db, context)
    ]


@router.post(f"{ORGANIZATION}/invitations", status_code=status.HTTP_201_CREATED)
def invite(
    body: InvitationCreate, context: AdminContext, db: DbSession, limits: RequestLimits
) -> list[InvitedResponse]:
    """Invite up to 500 people at once. Returns the secret of each link, which is shown only now, or
    sends the links by email."""
    limits.invite(context.user_id)
    results = service.invite(db, context, body.emails, Role(body.role), by_email=body.send_by_email)
    return [InvitedResponse(**vars(invited)) for invited in results]


@router.post(f"{ORGANIZATION}/invitations/{{invitation_id}}/new-link")
def renew_invitation(
    invitation_id: UUID, context: AdminContext, db: DbSession, limits: RequestLimits
) -> InvitedResponse:
    """A new link for one that was lost, has expired or is locked. The old one stops working."""
    limits.invite(context.user_id)
    return InvitedResponse(**vars(service.renew_invitation(db, context, invitation_id)))


@router.post(f"{ORGANIZATION}/invitations/{{invitation_id}}/send")
def send_invitation(
    invitation_id: UUID, context: AdminContext, db: DbSession, limits: RequestLimits
) -> InvitedResponse:
    """The same, but the new link is sent by email."""
    limits.invite(context.user_id)
    return InvitedResponse(**vars(service.send_invitation(db, context, invitation_id)))


@router.delete(
    f"{ORGANIZATION}/invitations/{{invitation_id}}", status_code=status.HTTP_204_NO_CONTENT
)
def cancel_invitation(invitation_id: UUID, context: AdminContext, db: DbSession) -> None:
    service.cancel_invitation(db, context, invitation_id)


@router.get(f"{ORGANIZATION}/join-requests")
def list_waiting(context: AdminContext, db: DbSession) -> list[WaitingResponse]:
    """Who asks to join, the longest waiting first."""
    return [
        WaitingResponse(
            id=request.id, name=user.name, email=user.email, created_at=request.created_at
        )
        for request, user in service.list_requests(db, context)
    ]


@router.post(f"{ORGANIZATION}/join-requests/decide")
def decide(body: Decision, context: AdminContext, db: DbSession) -> DecisionResponse:
    """Accept or reject many requests at once. Accepted people are ordinary members."""
    decided = service.decide(db, context, body.request_ids, body.accept)
    return DecisionResponse(decided=decided)
