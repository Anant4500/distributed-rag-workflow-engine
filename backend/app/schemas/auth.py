import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.names import PersonName


class RegisterRequest(BaseModel):
    name: PersonName
    email: EmailStr
    # Length matters more than symbols. The maximum stops huge inputs from tying up the hasher.
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class PasswordForgotten(BaseModel):
    email: EmailStr


class AccountLinkLookUp(BaseModel):
    secret: str = Field(min_length=1, max_length=200)  # the part behind the "#"


class PasswordReset(BaseModel):
    secret: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=128)


class AccountLinkResponse(BaseModel):
    email: str


class UserUpdate(BaseModel):
    name: PersonName


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None  # None for people who registered before there were names
    # Until then, they cannot ask to join or create an organization.
    must_confirm_email: bool
    created_at: datetime


class SessionResponse(BaseModel):
    """The refresh token is not here: it is only ever sent as an httpOnly cookie."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 (a token type, not a secret)
    expires_in: int
    user: UserResponse
