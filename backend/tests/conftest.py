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
# PostgreSQL normally waits for the disk after each change, in case the computer loses power. Test
# data does not need that, and the tests get faster (370 instead of 470 seconds when measured).
# Nothing else changes: not what is visible to whom, and not what is locked.
os.environ["PGOPTIONS"] = "-c synchronous_commit=off"
os.environ["S3_BUCKET"] = "documents-test"
os.environ["S3_PUBLIC_ENDPOINT_URL"] = ""  # tests open signed links from where the API runs
os.environ["MAX_UPLOAD_BYTES"] = "200000"  # small, so limits can be tested quickly
# An in-process queue: test jobs must never reach the development worker.
os.environ["CELERY_BROKER_URL"] = "memory://"
# Tests never contact a real provider, whatever the developer's .env says.
os.environ["LLM_PROVIDER"] = "fake"
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_SECOND_PROVIDER"] = "none"
os.environ["LLM_ROUTING"] = "off"
os.environ["ANSWER_CHECK"] = "off"
os.environ["GROQ_API_KEY"] = ""
os.environ["GROQ_REASONING_EFFORT"] = "medium"
os.environ["LLM_TIMEOUT_SECONDS"] = "45"
os.environ["LLM_THINKING_LEVEL"] = "low"
os.environ["EMBEDDING_MODEL"] = "BAAI/bge-small-en-v1.5"
os.environ["RETRIEVAL_MODE"] = "vector"
# Most tests expect the model to be called each time. Those of the cache switch it on.
os.environ["ANSWER_CACHE"] = "off"
# Tests ask, upload and register far more often than any person. Those of the limits switch them on.
os.environ["RATE_LIMITS"] = "off"
# Never the development cache, which is in database 0.
os.environ["REDIS_URL"] = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")[:-1] + "3"
os.environ["MAX_CHUNKS_PER_DOCUMENT"] = "20"
os.environ["JWT_SECRET"] = "test-only-signing-key-" + "x" * 32

from collections.abc import Callable, Iterator  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from pathlib import Path  # noqa: E402
from uuid import UUID  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.storage import create_s3_client, ensure_bucket  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]

# A second, independent protection, in case a test builds the Gemini adapter itself and forgets to
# simulate the network. Only the adapter uses httpx's asynchronous transport.
_send = httpx.AsyncHTTPTransport.handle_async_request


async def _only_this_computer(self, request: httpx.Request) -> httpx.Response:
    if request.url.host not in ("127.0.0.1", "localhost"):
        raise AssertionError(f"a test tried to contact {request.url.host}")
    return await _send(self, request)


httpx.AsyncHTTPTransport.handle_async_request = _only_this_computer


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return config


@pytest.fixture(scope="session")
def migrated_db() -> None:
    """Bring the test database schema up to date once per test run (runs as the owner role)."""
    assert get_settings().postgres_db.endswith("_test"), "refusing to migrate a non-test database"
    command.upgrade(alembic_config(), "head")


@pytest.fixture(scope="session")
def bucket():
    """The test bucket, emptied once per test run."""
    settings = get_settings()
    assert settings.s3_bucket.endswith("-test"), "refusing to empty a non-test bucket"
    ensure_bucket(settings)
    s3 = create_s3_client(settings)
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=settings.s3_bucket):
        for item in page.get("Contents", []):
            s3.delete_object(Bucket=settings.s3_bucket, Key=item["Key"])
    return s3


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def owner_engine(migrated_db: None) -> Iterator[Engine]:
    """Connects as the table owner, which RLS does not restrict.

    Only for arranging data and checking what is REALLY in a table. The code under test always
    uses the restricted runtime role.
    """
    engine = create_engine(get_settings().migrations_database_url, poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(owner_engine: Engine) -> None:
    """Start the test with empty tables.

    All data belongs to an organization or a user, so deleting those cascades to the rest. For a
    handful of rows this is much faster than TRUNCATE.
    """
    with owner_engine.begin() as conn:
        conn.execute(text("DELETE FROM organizations"))
        conn.execute(text("DELETE FROM users"))


PASSWORD = "correct-horse-battery"


@dataclass
class ApiUser:
    """A signed-in user with their own browser (cookie jar)."""

    id: UUID
    email: str
    http: TestClient

    def create_org(self, name: str) -> str:
        response = self.http.post("/api/v1/organizations", json={"name": name})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def add_member(self, org_id: str, email: str, role: str = "member"):
        return self.http.post(
            f"/api/v1/organizations/{org_id}/members", json={"email": email, "role": role}
        )


@pytest.fixture
def new_user(clean_db: None) -> Callable[[str], ApiUser]:
    """Factory: `new_user("alice")` registers alice@example.com and signs her in."""
    app = create_app()

    def make(name: str) -> ApiUser:
        http = TestClient(app)
        email = f"{name}@example.com"
        response = http.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
        assert response.status_code == 201, response.text
        body = response.json()
        http.headers["Authorization"] = f"Bearer {body['access_token']}"
        return ApiUser(id=UUID(body["user"]["id"]), email=email, http=http)

    return make


@dataclass
class TwoTenants:
    alice: ApiUser  # owner of org_a only
    bob: ApiUser  # owner of org_b only
    org_a: str
    org_b: str


@pytest.fixture
def tenants(new_user: Callable[[str], ApiUser]) -> TwoTenants:
    alice, bob = new_user("alice"), new_user("bob")
    return TwoTenants(alice, bob, alice.create_org("Org A"), bob.create_org("Org B"))
