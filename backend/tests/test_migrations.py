from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import text

from app.services.join_codes import read_join_code
from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


def test_models_match_migrations(migrated_db: None) -> None:
    """Fails if a model was changed without writing a migration."""
    command.check(alembic_config())


def test_keyword_column_is_filled_for_existing_chunks(clean_db, owner_engine) -> None:
    """Documents processed before keyword search existed must be searchable without reprocessing."""
    org, document = uuid4(), uuid4()
    command.downgrade(alembic_config(), "0005_chat")
    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:org, 'Old', 'old')"),
                {"org": org},
            )
            conn.execute(
                text(
                    "INSERT INTO documents (id, organization_id, storage_key, filename, "
                    "mime_type, size_bytes, checksum, status) "
                    "VALUES (:id, :org, 'k', 'f', 'm', 1, 'c', 'ready')"
                ),
                {"id": document, "org": org},
            )
            conn.execute(
                text(
                    "INSERT INTO document_chunks (id, organization_id, document_id, chunk_index, "
                    "content, embedding) VALUES (gen_random_uuid(), :org, :doc, 0, "
                    "'Batteries are replaced yearly', array_fill(1, ARRAY[384])::vector)"
                ),
                {"org": org, "doc": document},
            )
    finally:
        command.upgrade(alembic_config(), "head")
    with owner_engine.connect() as conn:
        words = conn.execute(text("SELECT tsvector_to_array(content_tsv) FROM document_chunks"))
        assert words.scalar_one() == ["batteri", "replac", "year"]


def test_existing_usage_rows_survive_the_cache_columns(clean_db, owner_engine) -> None:
    org = uuid4()
    command.downgrade(alembic_config(), "0006_keyword_search")
    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:org, 'Old', 'old')"),
                {"org": org},
            )
            conn.execute(
                text(
                    "INSERT INTO usage_logs (id, organization_id, outcome, provider, model, "
                    "retrieval_ms, retrieved) "
                    "VALUES (gen_random_uuid(), :org, 'answered', 'p', 'm', 1, '[]')"
                ),
                {"org": org},
            )
    finally:
        command.upgrade(alembic_config(), "head")
    with owner_engine.connect() as conn:
        columns = "outcome, cache_result, route_reason, fallback_from, check_result, check_ms"
        rows = conn.execute(text(f"SELECT {columns} FROM usage_logs")).all()
    assert rows == [("answered", None, None, None, None, None)]


def test_existing_organizations_get_an_id_and_people_stay(clean_db, owner_engine) -> None:
    command.downgrade(alembic_config(), "0009_workflows")
    try:
        with owner_engine.begin() as conn:
            for number in range(3):
                conn.execute(
                    text(
                        "INSERT INTO organizations (id, name, slug) "
                        "VALUES (gen_random_uuid(), 'Acme Corp', :slug)"
                    ),
                    {"slug": f"acme-{number}"},
                )
            conn.execute(
                text(
                    "INSERT INTO users (id, email, password_hash) "
                    "VALUES (gen_random_uuid(), 'carol@example.com', 'hash')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (id, organization_id, user_id, role) "
                    "SELECT gen_random_uuid(), o.id, u.id, 'admin' FROM organizations o, users u"
                )
            )
    finally:
        command.upgrade(alembic_config(), "head")
    with owner_engine.connect() as conn:
        organizations = conn.execute(text("SELECT join_code, join_by_code FROM organizations"))
        codes, allowed = zip(*organizations, strict=True)
        assert len(set(codes)) == 3
        assert all(read_join_code(code) == code and code.startswith("ACME-") for code in codes)
        assert set(allowed) == {True}
        people = conn.execute(text("SELECT email, password_hash, name FROM users")).all()
        assert people == [("carol@example.com", "hash", None)]
        roles = conn.execute(text("SELECT role, status FROM memberships")).all()
        assert roles == [("admin", "active")] * 3


def test_editors_become_members_without_the_new_role(clean_db, owner_engine) -> None:
    """Going back must not leave somebody with more rights than before."""
    user, org = uuid4(), uuid4()
    add = {
        "users": "(id, email, password_hash) VALUES (:user, 'a@b.co', 'x')",
        "organizations": (
            "(id, name, slug, join_code, color) VALUES (:org, 'A', 'a', 'A-AAAA-AAAA', 'green')"
        ),
        "memberships": (
            "(id, organization_id, user_id, role) VALUES (gen_random_uuid(), :org, :user, 'editor')"
        ),
    }
    with owner_engine.begin() as conn:
        for table, values in add.items():
            conn.execute(text(f"INSERT INTO {table} {values}"), {"user": user, "org": org})
    command.downgrade(alembic_config(), "0012_emails")
    try:
        with owner_engine.connect() as conn:
            assert conn.scalar(text("SELECT role FROM memberships")) == "member"
    finally:
        command.upgrade(alembic_config(), "head")


def test_existing_accounts_count_as_confirmed(clean_db, owner_engine) -> None:
    """Nobody could confirm an address before there were emails, so nobody may be locked out."""
    command.downgrade(alembic_config(), "0011_colors")
    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO users (id, email, password_hash) VALUES (:id, 'a@b.co', 'x')"),
                {"id": uuid4()},
            )
    finally:
        command.upgrade(alembic_config(), "head")
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT email_confirmed_at IS NOT NULL FROM users"))


def test_existing_organizations_get_different_colors(clean_db, owner_engine) -> None:
    command.downgrade(alembic_config(), "0010_joining")
    try:
        with owner_engine.begin() as conn:
            for number in range(9):
                conn.execute(
                    text(
                        "INSERT INTO organizations (id, name, slug, join_code, created_at) VALUES "
                        "(gen_random_uuid(), 'Acme', :slug, :slug, now() + :number * interval '1s')"
                    ),
                    {"slug": f"acme-{number}", "number": number},
                )
    finally:
        command.upgrade(alembic_config(), "head")
    with owner_engine.connect() as conn:
        rows = conn.execute(text("SELECT color FROM organizations ORDER BY created_at"))
        colors = list(rows.scalars())
    assert colors[:4] == ["green", "blue", "berry", "ochre"]
    assert len(set(colors[:8])) == 8
    assert colors[8] == colors[0]  # there are only eight
