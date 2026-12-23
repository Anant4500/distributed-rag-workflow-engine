"""How people join: names, organization IDs, invitations and join requests.

Revision ID: 0010_joining
Revises: 0009_workflows
Create Date: 2026-12-23
"""

import re
import secrets
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0010_joining"
down_revision: str | None = "0009_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _code(name: str) -> str:
    """As in app/services/joining.py on this day. A migration must not change when the app does."""
    letters = unicodedata.normalize("NFKD", name).upper()
    prefix = re.sub(r"[^A-Z]", "", letters)[:4] or "ORG"
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    first, second = ("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2))
    return f"{prefix}-{first}-{second}"


def _organization_id() -> sa.Column:
    return sa.Column(
        "organization_id",
        sa.Uuid(),
        sa.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )


def _person(name: str, ondelete: str, *, nullable: bool) -> sa.Column:
    return sa.Column(
        name, sa.Uuid(), sa.ForeignKey("users.id", ondelete=ondelete), nullable=nullable
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    # NULL for people who registered before there were names.
    op.add_column("users", sa.Column("name", sa.String(100)))

    op.add_column("organizations", sa.Column("join_code", sa.String(20)))
    op.add_column(
        "organizations",
        sa.Column("join_by_code", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    connection = op.get_bind()
    for organization_id, name in connection.execute(sa.text("SELECT id, name FROM organizations")):
        connection.execute(
            sa.text("UPDATE organizations SET join_code = :code WHERE id = :id"),
            {"code": _code(name), "id": organization_id},
        )
    op.alter_column("organizations", "join_code", nullable=False)
    op.create_unique_constraint("uq_organizations_join_code", "organizations", ["join_code"])

    # Only open invitations. A used or canceled one is deleted, so its link finds nothing.
    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _person("invited_by", "SET NULL", nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
        _created_at(),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        sa.UniqueConstraint("organization_id", "email", name="uq_invitations_organization_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_invitations_email_lowercase")),
        # Nobody can be invited as an owner.
        sa.CheckConstraint("role IN ('admin', 'member')", name=op.f("ck_invitations_role")),
    )
    op.create_index("ix_invitations_invited_by", "invitations", ["invited_by"])

    op.create_table(
        "join_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _organization_id(),
        _person("user_id", "CASCADE", nullable=False),
        sa.Column("status", sa.String(20), server_default="waiting", nullable=False),
        _person("decided_by", "SET NULL", nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        _created_at(),
        sa.CheckConstraint(
            "status IN ('waiting', 'accepted', 'rejected')", name=op.f("ck_join_requests_status")
        ),
    )
    op.create_index("ix_join_requests_organization", "join_requests", ["organization_id", "status"])
    op.create_index("ix_join_requests_user", "join_requests", ["user_id"])
    # At most one open request per person and organization, even if the button is clicked twice.
    op.create_index(
        "uq_join_requests_waiting",
        "join_requests",
        ["organization_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'waiting'"),
    )

    in_organization = "organization_id = app_current_org_id()"
    is_own = "user_id = app_current_user_id()"
    for table in ("invitations", "join_requests"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY invitations_tenant ON invitations "
        f"USING ({in_organization}) WITH CHECK ({in_organization})"
    )
    # People outside the organization see their own request and may take it back. They cannot change
    # it: accepting is an UPDATE, which needs the organization.
    op.execute(
        "CREATE POLICY join_requests_select ON join_requests FOR SELECT "
        f"USING ({in_organization} OR {is_own})"
    )
    op.execute(
        "CREATE POLICY join_requests_insert ON join_requests FOR INSERT "
        f"WITH CHECK ({in_organization} AND {is_own} AND status = 'waiting')"
    )
    op.execute(
        "CREATE POLICY join_requests_update ON join_requests FOR UPDATE "
        f"USING ({in_organization}) WITH CHECK ({in_organization})"
    )
    op.execute(
        "CREATE POLICY join_requests_delete ON join_requests FOR DELETE "
        f"USING ({is_own} AND status = 'waiting')"
    )

    # Somebody who joins is not a member yet, so RLS hides the organization from them. These three
    # functions may look past it. Each answers one question and returns as little as possible.
    functions = {
        # Which invitation belongs to this link? Only the holder of the link knows the hash.
        "app_find_invitation(text)": """
            CREATE FUNCTION app_find_invitation(wanted_hash text)
            RETURNS TABLE (organization_id uuid, invitation_id uuid)
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
            AS $$
                SELECT invitation.organization_id, invitation.id
                FROM public.invitations AS invitation
                WHERE invitation.token_hash = wanted_hash
            $$
        """,
        # Which organization has this ID, if it lets people ask to join?
        "app_find_organization(text)": """
            CREATE FUNCTION app_find_organization(wanted_code text)
            RETURNS uuid
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
            AS $$
                SELECT organization.id FROM public.organizations AS organization
                WHERE organization.join_code = wanted_code AND organization.join_by_code
            $$
        """,
        # Where did the current user ask to join, and what became of it? The newest request for
        # each organization, without those that led to a membership or were rejected long ago.
        "app_my_join_requests()": """
            CREATE FUNCTION app_my_join_requests()
            RETURNS TABLE (id uuid, organization_name text, status text, created_at timestamptz)
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
            AS $$
                SELECT newest.id, newest.name, newest.status, newest.created_at
                FROM (
                    SELECT DISTINCT ON (request.organization_id)
                        request.id, organization.name::text, request.status::text,
                        request.created_at, request.decided_at, request.organization_id
                    FROM public.join_requests AS request
                    JOIN public.organizations AS organization
                        ON organization.id = request.organization_id
                    WHERE request.user_id = public.app_current_user_id()
                    ORDER BY request.organization_id, request.created_at DESC
                ) AS newest
                WHERE (newest.status = 'waiting' OR newest.status = 'rejected'
                       AND newest.decided_at > now() - interval '30 days')
                AND NOT EXISTS (
                    SELECT 1 FROM public.memberships AS membership
                    WHERE membership.organization_id = newest.organization_id
                    AND membership.user_id = public.app_current_user_id()
                )
                ORDER BY newest.created_at DESC
            $$
        """,
    }
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    for signature, definition in functions.items():
        op.execute(definition)
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f'GRANT EXECUTE ON FUNCTION {signature} TO "{role}"')


def downgrade() -> None:
    for signature in (
        "app_my_join_requests()",
        "app_find_organization(text)",
        "app_find_invitation(text)",
    ):
        op.execute(f"DROP FUNCTION {signature}")
    op.drop_table("join_requests")
    op.drop_table("invitations")
    op.drop_constraint("uq_organizations_join_code", "organizations")
    op.drop_column("organizations", "join_by_code")
    op.drop_column("organizations", "join_code")
    op.drop_column("users", "name")
