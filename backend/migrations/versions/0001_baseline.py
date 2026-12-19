"""Baseline: pgvector extension and runtime-role privileges.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-19

What this does:
- Makes sure the `vector` extension exists (the container init script already created it as
  superuser; on managed Postgres the bootstrap step does the same).
- Sets DEFAULT PRIVILEGES so every table/sequence the owner role creates in later migrations is
  automatically readable/writable by the runtime role -- but never alterable by it.
"""

import re
from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _runtime_role() -> str:
    role = get_settings().db_app_user
    # Role names are interpolated into DDL (identifiers can't be bind parameters), so only allow
    # plain lowercase identifiers.
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError(f"unsafe database role name: {role!r}")
    return role


def upgrade() -> None:
    role = _runtime_role()
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role}"
    )


def downgrade() -> None:
    role = _runtime_role()
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {role}"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {role}"
    )
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")
    # The extension is owned by the superuser that created it, so it is intentionally not dropped.
