"""The runtime role must not bypass row-level security or change the schema (ADR 0003)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.db.session import get_engine

pytestmark = pytest.mark.integration


def test_runtime_role_is_not_privileged(migrated_db: None) -> None:
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT current_user, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
    assert row.current_user == "app_user"
    assert row.rolsuper is False
    assert row.rolbypassrls is False
    assert row.rolcreaterole is False
    assert row.rolcreatedb is False


def test_runtime_role_cannot_create_tables(migrated_db: None) -> None:
    with get_engine().connect() as conn, pytest.raises(ProgrammingError) as excinfo:
        conn.execute(text("CREATE TABLE should_not_exist (id int)"))
    assert "permission denied" in str(excinfo.value).lower()


def test_pgvector_extension_is_installed(migrated_db: None) -> None:
    with get_engine().connect() as conn:
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
    assert version is not None
