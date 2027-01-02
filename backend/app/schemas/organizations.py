import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import Color, MembershipStatus, Role
from app.schemas.names import OrganizationName


class OrganizationCreate(BaseModel):
    name: OrganizationName


class OrganizationUpdate(BaseModel):
    color: Color


class OrganizationResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    color: Color
    created_at: datetime
    my_role: Role


class MemberRoleUpdate(BaseModel):
    role: Role


class MemberResponse(BaseModel):
    user_id: uuid.UUID
    name: str | None
    email: str
    role: Role
    status: MembershipStatus
    created_at: datetime
