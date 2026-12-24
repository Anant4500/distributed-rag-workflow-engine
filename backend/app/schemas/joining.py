import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models import Color, EmailStatus, JoinRequestStatus, Role
from app.schemas.names import PersonName

# Longer than any real one, so that spaces and dashes do not matter.
OrganizationCode = Annotated[str, StringConstraints(min_length=1, max_length=60)]
# The secret part of an invitation link.
Secret = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]


# --- For owners and admins ------------------------------------------------------------------------


class JoiningResponse(BaseModel):
    organization_code: str  # what people call the "organization ID"
    is_open: bool  # whether people without an invitation may ask to join with it
    can_send_emails: bool  # whether the app can send invitation links itself


class JoiningUpdate(BaseModel):
    is_open: bool


class InvitationCreate(BaseModel):
    # Texts and not addresses: a typing mistake in one must not stop the other 499.
    emails: Annotated[
        list[Annotated[str, StringConstraints(max_length=400)]], Field(min_length=1, max_length=500)
    ]
    role: Literal[Role.ADMIN, Role.EDITOR, Role.MEMBER] = Role.MEMBER
    send_by_email: bool = False  # otherwise somebody copies the links


class InvitedResponse(BaseModel):
    """`secret` is shown only here and never again, because just its hash is stored. There is none
    if the app sends the link."""

    email: str
    result: Literal["invited", "already_member", "already_invited", "not_an_email"]
    secret: str | None
    sent_by_email: bool


class InvitationResponse(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    state: Literal["open", "expired", "locked"]
    invited_by_email: str | None
    # What became of the email with the link. None if somebody copied the link instead.
    email_status: EmailStatus | None
    can_manage: bool
    expires_at: datetime
    created_at: datetime


class WaitingResponse(BaseModel):
    id: uuid.UUID
    name: str | None
    email: str
    created_at: datetime


class Decision(BaseModel):
    request_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]
    accept: bool


class DecisionResponse(BaseModel):
    decided: int  # fewer than asked for if somebody else was faster


# --- For people who join --------------------------------------------------------------------------


class InvitationLookUp(BaseModel):
    secret: Secret


class InvitationPreview(BaseModel):
    organization_name: str
    organization_color: Color
    email: str
    role: Role
    has_account: bool
    expires_at: datetime


class InvitationRegister(BaseModel):
    """There is no email here: it is always the one that was invited."""

    secret: Secret
    organization_code: OrganizationCode
    name: PersonName
    password: Password


class InvitationAccept(BaseModel):
    secret: Secret
    organization_code: OrganizationCode


class JoinRequestCreate(BaseModel):
    organization_code: OrganizationCode


class JoinRequestResponse(BaseModel):
    id: uuid.UUID
    organization_name: str
    organization_color: Color
    status: JoinRequestStatus
    created_at: datetime
