"""Shared pytest fixtures.

Safety rule: tests ALWAYS run against the `<name>_test` database, never the development one,
because later tests create and delete data freely.
"""

import os

# Must run before anything imports app settings.
os.environ["ENVIRONMENT"] = "test"
_db = os.environ.get("POSTGRES_DB", "ragengine")
if not _db.endswith("_test"):
    os.environ["POSTGRES_DB"] = f"{_db}_test"

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def migrated_db() -> None:
    """Bring the test database schema up to date once per test run (runs as the owner role)."""
    assert get_settings().postgres_db.endswith("_test"), "refusing to migrate a non-test database"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client
