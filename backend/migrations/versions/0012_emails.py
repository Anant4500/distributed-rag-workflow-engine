"""Emails: a list of what has to be sent, links for "forgot password", and confirmed addresses.

Revision ID: 0012_emails
Revises: 0011_colors
Create Date: 2026-12-24
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0012_emails"
down_revision: str | None = "0011_colors"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _reference(name: str, target: str, *, nullable: bool, ondelete: str = "CASCADE") -> sa.Column:
    return sa.Column(
        name, sa.Uuid(), sa.ForeignKey(f"{target}.id", ondelete=ondelete), nullable=nullable
    )


def _time(name: str, *, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, **more)


def upgrade() -> None:
    # Nobody could confirm an address before today, so nobody may be locked out for that.
    op.add_column("users", _time("email_confirmed_at", nullable=True))
    op.execute("UPDATE users SET email_confirmed_at = now()")

    # Whether only the mailbox of the invited person has the link. Then using it proves that the
    # address is theirs. A link that an owner has copied proves nothing.
    op.add_column(
        "invitations",
        sa.Column("sent_by_email", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    # Like refresh_tokens: found by the hash of a secret, before it is known who somebody is. So
    # there is no row-level security, and nothing in here is worth stealing.
    op.create_table(
        "account_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _reference("user_id", "users", nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _time("expires_at"),
        _time("created_at", server_default=sa.func.now()),
        sa.UniqueConstraint("token_hash", name="uq_account_links_token_hash"),
        # A new link replaces the old one.
        sa.UniqueConstraint("user_id", "purpose", name="uq_account_links_user_purpose"),
        sa.CheckConstraint(
            "purpose IN ('password_reset', 'confirm_address')",
            name=op.f("ck_account_links_purpose"),
        ),
    )

    # What has to be sent, and never the text or a link: the worker makes both just before sending.
    op.create_table(
        "emails",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _reference("user_id", "users", nullable=True),
        _reference("organization_id", "organizations", nullable=True),
        # If an invitation is canceled or used, its email is not sent any more. The row stays,
        # because it counts for the daily number of the organization.
        _reference("invitation_id", "invitations", nullable=True, ondelete="SET NULL"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(50)),
        _time("due_at"),
        _time("created_at", server_default=sa.func.now()),
        _time("sent_at", nullable=True),
        sa.CheckConstraint(
            "kind IN ('password_reset', 'confirm_address', 'password_changed', 'invitation', "
            "'request_accepted', 'request_rejected')",
            name=op.f("ck_emails_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'failed')", name=op.f("ck_emails_status")
        ),
        sa.CheckConstraint(
            "user_id IS NOT NULL OR organization_id IS NOT NULL", name=op.f("ck_emails_owner")
        ),
    )
    op.create_index("ix_emails_user", "emails", ["user_id"])
    op.create_index("ix_emails_organization", "emails", ["organization_id", "created_at"])
    op.create_index("ix_emails_invitation", "emails", ["invitation_id"])
    op.create_index(
        "ix_emails_due",
        "emails",
        ["due_at"],
        postgresql_where=sa.text("status IN ('queued', 'sending')"),
    )
    # An email belongs to an organization, or to one person if it is about their account.
    rule = (
        "organization_id = app_current_org_id() "
        "OR (organization_id IS NULL AND user_id = app_current_user_id())"
    )
    op.execute("ALTER TABLE emails ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY emails_tenant ON emails USING ({rule}) WITH CHECK ({rule})")

    # As in 0004: the sweep must find overdue emails of everybody, which RLS forbids to the worker's
    # role. This function returns only IDs. It also forgets what nobody needs any more.
    op.execute(
        """
        CREATE FUNCTION app_requeue_overdue_emails(max_emails integer)
        RETURNS TABLE (email_id uuid, user_id uuid, organization_id uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            WITH old_emails AS (
                DELETE FROM public.emails AS email
                WHERE email.status IN ('sent', 'failed')
                AND email.created_at < now() - interval '30 days'
            ), old_links AS (
                DELETE FROM public.account_links AS link
                WHERE link.expires_at < now() - interval '1 day'
            )
            UPDATE public.emails AS email
            SET status = 'queued', due_at = now() + interval '5 minutes'
            WHERE email.id IN (
                SELECT overdue.id FROM public.emails AS overdue
                WHERE overdue.status IN ('queued', 'sending') AND overdue.due_at <= now()
                ORDER BY overdue.due_at
                LIMIT least(max_emails, 1000)
                FOR UPDATE SKIP LOCKED
            )
            RETURNING email.id, email.user_id, email.organization_id
        $$
        """
    )
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    op.execute("REVOKE ALL ON FUNCTION app_requeue_overdue_emails(integer) FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION app_requeue_overdue_emails(integer) TO "{role}"')


def downgrade() -> None:
    op.execute("DROP FUNCTION app_requeue_overdue_emails(integer)")
    op.drop_table("emails")
    op.drop_table("account_links")
    op.drop_column("invitations", "sent_by_email")
    op.drop_column("users", "email_confirmed_at")
