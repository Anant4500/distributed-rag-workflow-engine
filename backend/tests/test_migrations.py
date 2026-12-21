from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import text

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
