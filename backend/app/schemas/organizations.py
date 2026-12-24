import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models import Color, MembershipStatus, Role


class OrganizationCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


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
