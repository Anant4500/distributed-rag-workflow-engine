"""Every organization has a color, so that people always see where they are.

Revision ID: 0011_colors
Revises: 0010_joining
Create Date: 2026-12-24
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0011_colors"
down_revision: str | None = "0010_joining"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLORS = ("green", "blue", "berry", "ochre", "teal", "violet", "rust", "olive")


def _replace_my_join_requests(*, with_color: bool) -> None:
    """As in 0010, and with the color, so that people see the one of the organization they asked.

    A function cannot get another column, so it is created again, with the same permissions.
    """
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    returned, chosen, found = (
        ("organization_color text, ", "newest.color, ", "organization.color::text, ")
        if with_color
        else ("", "", "")
    )
    op.execute("DROP FUNCTION app_my_join_requests()")
    op.execute(f"""
        CREATE FUNCTION app_my_join_requests()
        RETURNS TABLE (
            id uuid, organization_name text, {returned}status text, created_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT newest.id, newest.name, {chosen}newest.status, newest.created_at
            FROM (
                SELECT DISTINCT ON (request.organization_id)
                    request.id, organization.name::text, {found}request.status::text,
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
    """)
    op.execute("REVOKE ALL ON FUNCTION app_my_join_requests() FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION app_my_join_requests() TO "{role}"')


def upgrade() -> None:
    names = ", ".join(f"'{color}'" for color in COLORS)
    op.add_column("organizations", sa.Column("color", sa.String(20)))
    # One after the other, the oldest first.
    op.execute(f"""
        UPDATE organizations SET color = (ARRAY[{names}])[1 + (numbered.number - 1) % {len(COLORS)}]
        FROM (
            SELECT id, row_number() OVER (ORDER BY created_at, id) AS number FROM organizations
        ) AS numbered
        WHERE numbered.id = organizations.id
    """)
    op.alter_column("organizations", "color", nullable=False)
    op.create_check_constraint(
        op.f("ck_organizations_color"), "organizations", f"color IN ({names})"
    )
    _replace_my_join_requests(with_color=True)


def downgrade() -> None:
    _replace_my_join_requests(with_color=False)
    op.drop_column("organizations", "color")
