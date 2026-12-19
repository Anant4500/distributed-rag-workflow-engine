"""Users, refresh tokens, organizations, memberships, audit logs and their RLS policies.

Revision ID: 0002_identity_and_tenancy
Revises: 0001_baseline
Create Date: 2026-12-19

RLS in one paragraph: the application puts the signed-in user and the verified organization into
two transaction-local settings. The policies below compare every row with those settings. With
RLS enabled, anything no policy allows is denied, and an unset setting becomes NULL, which equals
nothing. So the failure mode of a bug is "no rows", not "another tenant's rows".
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0002_identity_and_tenancy"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    # --- Global identity tables (no tenant, so no RLS) -----------------------------------
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _created_at(),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        _created_at(),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])

    # --- Tenant tables ---------------------------------------------------------------------
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        _created_at(),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_table(
        "memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        _created_at(),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_memberships_organization_user"),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'member')", name=op.f("ck_memberships_role")
        ),
        sa.CheckConstraint("status IN ('active', 'suspended')", name=op.f("ck_memberships_status")),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64)),
        _created_at(),
    )
    op.create_index(
        "ix_audit_logs_organization_created", "audit_logs", ["organization_id", "created_at"]
    )

    # --- Tenant context helpers --------------------------------------------------------------
    # current_setting(..., true) returns NULL instead of an error when unset. NULLIF also maps
    # '' to NULL, which is what Postgres leaves behind after a SET LOCAL transaction ends.
    for function, setting in (
        ("app_current_user_id", "app.current_user_id"),
        ("app_current_org_id", "app.current_org_id"),
    ):
        op.execute(
            f"CREATE FUNCTION {function}() RETURNS uuid LANGUAGE sql STABLE "
            f"AS $$ SELECT NULLIF(current_setting('{setting}', true), '')::uuid $$"
        )

    # --- Row-level security ------------------------------------------------------------------
    for table in ("organizations", "memberships", "audit_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    # memberships: you can always see your own (needed to list your organizations and to verify
    # access); everyone else's only inside the current organization. Writes: current org only.
    op.execute(
        "CREATE POLICY memberships_select ON memberships FOR SELECT USING "
        "(user_id = app_current_user_id() OR organization_id = app_current_org_id())"
    )
    op.execute(
        "CREATE POLICY memberships_insert ON memberships FOR INSERT "
        "WITH CHECK (organization_id = app_current_org_id())"
    )
    op.execute(
        "CREATE POLICY memberships_update ON memberships FOR UPDATE "
        "USING (organization_id = app_current_org_id()) "
        "WITH CHECK (organization_id = app_current_org_id())"
    )
    op.execute(
        "CREATE POLICY memberships_delete ON memberships FOR DELETE "
        "USING (organization_id = app_current_org_id())"
    )

    # organizations: the current one, plus those where the current user is an active member.
    op.execute(
        "CREATE POLICY organizations_select ON organizations FOR SELECT USING "
        "(id = app_current_org_id() OR EXISTS (SELECT 1 FROM memberships m "
        "WHERE m.organization_id = organizations.id AND m.user_id = app_current_user_id() "
        "AND m.status = 'active'))"
    )
    op.execute(
        "CREATE POLICY organizations_insert ON organizations FOR INSERT "
        "WITH CHECK (id = app_current_org_id())"
    )
    op.execute(
        "CREATE POLICY organizations_update ON organizations FOR UPDATE "
        "USING (id = app_current_org_id()) WITH CHECK (id = app_current_org_id())"
    )
    # No DELETE policy: the application cannot delete organizations.

    # audit_logs: append-only. There are no UPDATE/DELETE policies, and the runtime role also
    # loses the privilege itself, so application code cannot rewrite history.
    op.execute(
        "CREATE POLICY audit_logs_select ON audit_logs FOR SELECT "
        "USING (organization_id = app_current_org_id())"
    )
    op.execute(
        "CREATE POLICY audit_logs_insert ON audit_logs FOR INSERT "
        "WITH CHECK (organization_id = app_current_org_id())"
    )
    # The role name was validated against a strict pattern by migration 0001.
    op.execute(f"REVOKE UPDATE, DELETE ON audit_logs FROM {get_settings().db_app_user}")


def downgrade() -> None:
    # The organizations policy refers to memberships, so drop it before the tables.
    op.execute("DROP POLICY organizations_select ON organizations")
    op.drop_table("audit_logs")
    op.drop_table("memberships")
    op.drop_table("organizations")
    op.execute("DROP FUNCTION app_current_org_id()")
    op.execute("DROP FUNCTION app_current_user_id()")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
