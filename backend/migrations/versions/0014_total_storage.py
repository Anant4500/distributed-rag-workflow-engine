"""How much all organizations store together, so that nobody can fill the disk of the server.

Revision ID: 0014_total_storage
Revises: 0013_editor_role
Create Date: 2027-01-02
"""

import re
from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0014_total_storage"
down_revision: str | None = "0013_editor_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # As in 0004: RLS shows the app only the documents of one organization. This function looks past
    # it, and returns a single number that belongs to nobody.
    op.execute(
        """
        CREATE FUNCTION app_stored_bytes()
        RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
        AS $$
            SELECT coalesce(sum(document.size_bytes), 0)::bigint FROM public.documents AS document
        $$
        """
    )
    role = get_settings().db_app_user
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("DB_APP_USER is not a valid role name")
    op.execute("REVOKE ALL ON FUNCTION app_stored_bytes() FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION app_stored_bytes() TO "{role}"')


def downgrade() -> None:
    op.execute("DROP FUNCTION app_stored_bytes()")
