"""A fourth role: editors manage documents, and members only use them.

Revision ID: 0013_editor_role
Revises: 0012_emails
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013_editor_role"
down_revision: str | None = "0012_emails"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _allow(table: str, *roles: str) -> None:
    names = ", ".join(f"'{role}'" for role in roles)
    op.drop_constraint(op.f(f"ck_{table}_role"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_role"), table, f"role IN ({names})")


def upgrade() -> None:
    # Nobody gets the new role by this. Members can no longer add documents, and an owner decides
    # who may.
    _allow("memberships", "owner", "admin", "editor", "member")
    _allow("invitations", "admin", "editor", "member")  # nobody can be invited as an owner


def downgrade() -> None:
    # Less than an editor may do is safe, and more would not be.
    for table in ("memberships", "invitations"):
        op.execute(f"UPDATE {table} SET role = 'member' WHERE role = 'editor'")
    _allow("memberships", "owner", "admin", "member")
    _allow("invitations", "admin", "member")
