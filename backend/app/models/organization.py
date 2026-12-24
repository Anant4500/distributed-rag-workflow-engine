"""Tenant tables. All of them are protected by RLS (migration 0002)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum


class Role(enum.StrEnum):
    """Each one may do what the one below may, and a little more. Compare them with `rank` and never
    with `is not Role.MEMBER`: that would let a new role in everywhere."""

    OWNER = "owner"  # decides everything
    ADMIN = "admin"  # also manages people, and what external AI may read
    EDITOR = "editor"  # also manages documents
    MEMBER = "member"  # uses the documents

    @property
    def rank(self) -> int:
        return {"member": 1, "editor": 2, "admin": 3, "owner": 4}[self.value]


class MembershipStatus(enum.StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Color(enum.StrEnum):
    """Shows people where they are. The website knows what each one looks like."""

    GREEN = "green"
    BLUE = "blue"
    BERRY = "berry"
    OCHRE = "ochre"
    TEAL = "teal"
    VIOLET = "violet"
    RUST = "rust"
    OLIVE = "olive"


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    color: Mapped[Color] = mapped_column(text_enum(Color))
    # The "organization ID" that people enter once to join, such as "ACME-7K3P-9QXM".
    join_code: Mapped[str] = mapped_column(String(20), unique=True)
    # Whether people without an invitation may ask to join with it.
    join_by_code: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_memberships_organization_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[Role] = mapped_column(text_enum(Role))
    status: Mapped[MembershipStatus] = mapped_column(
        text_enum(MembershipStatus), default=MembershipStatus.ACTIVE, server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    """Append-only record of security-relevant actions inside an organization."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_organization_created", "organization_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
