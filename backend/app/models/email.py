"""Emails that have to be sent, and the links in those about an account. See ADR 0017."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, text_enum


class EmailKind(enum.StrEnum):
    PASSWORD_RESET = "password_reset"  # noqa: S105 (a kind of email, not a password)
    CONFIRM_ADDRESS = "confirm_address"
    PASSWORD_CHANGED = "password_changed"  # noqa: S105
    INVITATION = "invitation"
    REQUEST_ACCEPTED = "request_accepted"
    REQUEST_REJECTED = "request_rejected"


class EmailStatus(enum.StrEnum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"  # handed to the mail server, which does not prove that it arrived
    FAILED = "failed"


class Email(Base):
    """One email that has to be sent, or was. It never contains the text or a link: the worker makes
    both just before sending. Protected by RLS (migration 0012), which also adds the CHECKs."""

    __tablename__ = "emails"
    __table_args__ = (
        Index("ix_emails_user", "user_id"),
        Index("ix_emails_organization", "organization_id", "created_at"),
        Index("ix_emails_invitation", "invitation_id"),
        Index(
            "ix_emails_due",
            "due_at",
            postgresql_where=text("status IN ('queued', 'sending')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    # None if the invitation was canceled, used, or got another link meanwhile.
    invitation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invitations.id", ondelete="SET NULL")
    )
    kind: Mapped[EmailKind] = mapped_column(text_enum(EmailKind))
    recipient: Mapped[str] = mapped_column(String(320))
    status: Mapped[EmailStatus] = mapped_column(
        text_enum(EmailStatus), default=EmailStatus.QUEUED, server_default="queued"
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(50))
    # If it is not done by then, something went wrong, and the sweep sends the message again.
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LinkPurpose(enum.StrEnum):
    PASSWORD_RESET = "password_reset"  # noqa: S105
    CONFIRM_ADDRESS = "confirm_address"


class AccountLink(Base):
    """The link in an email about an account. Only the hash of its secret is stored. A new link
    replaces the old one, and a used one is deleted."""

    __tablename__ = "account_links"
    __table_args__ = (UniqueConstraint("user_id", "purpose", name="uq_account_links_user_purpose"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[LinkPurpose] = mapped_column(text_enum(LinkPurpose))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
