"""Shared pytest fixtures.

Safety rule: tests ALWAYS run against the `<name>_test` database, never the development one,
because later tests create and delete data freely.
"""

import os
import re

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
# Most tests are not about emails. Those that are switch them on, with a mailbox of their own.
os.environ["EMAIL_DELIVERY"] = "off"
for _name in ("SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "EMAIL_FROM", "WEBSITE_URL"):
    os.environ.pop(_name, None)
os.environ["SMTP_HOST"] = "127.0.0.1"
os.environ["SMTP_USERNAME"] = os.environ["SMTP_PASSWORD"] = ""
os.environ["MAX_CHUNKS_PER_DOCUMENT"] = "20"
os.environ["JWT_SECRET"] = "test-only-signing-key-" + "x" * 32

import smtplib  # noqa: E402
from collections.abc import Callable, Iterator  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from email.message import EmailMessage  # noqa: E402
from pathlib import Path  # noqa: E402
from uuid import UUID  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import redis  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.redis_client import create_redis_client  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.emails import send_email  # noqa: E402
from app.services.rate_limits import get_rate_limiter  # noqa: E402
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


# The same for emails: whatever the settings say, a test reaches no mail server but its own.
_connect_smtp = smtplib.SMTP.connect


def _only_this_mail_server(self, host="localhost", port=0, *args, **kwargs):
    if host not in ("127.0.0.1", "localhost"):
        raise AssertionError(f"a test tried to contact the mail server {host}")
    return _connect_smtp(self, host, port, *args, **kwargs)


smtplib.SMTP.connect = _only_this_mail_server


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return config


@pytest.fixture(scope="session")
def migrated_db() -> None:
    """Bring the test database schema up to date once per test run (runs as the owner role)."""
    assert get_settings().postgres_db.endswith("_test"), "refusing to migrate a non-test database"
    command.upgrade(alembic_config(), "head")


def pytest_collection_finish(session: pytest.Session) -> None:
    """Stop before the first test if another project has our ports.

    Our tests empty the Redis database number 3. It must be ours and not that of a neighbor.
    """
    if not any(item.get_closest_marker("integration") for item in session.items):
        return
    if session.config.option.collectonly:
        return
    engine = create_engine(get_settings().database_url, poolclass=NullPool)
    try:
        engine.connect().close()
    except OperationalError:
        pytest.exit(
            "The test database does not let us in. Does another project use its port?",
            returncode=1,
        )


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


@pytest.fixture
def sql(owner_engine: Engine) -> Callable:
    """Run SQL as the owner of the tables, who sees all tenants. Returns the rows of a SELECT as
    dictionaries, and otherwise how many rows were changed."""

    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


PASSWORD = "correct-horse-battery"


class Mailbox:
    """Receives the emails of a test. It stands in for the worker AND for the mail server."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self.messages: list[EmailMessage] = []
        self.error: Exception | None = None  # what the mail server answers

    def send(self, message: EmailMessage) -> None:
        if self.error:
            raise self.error
        self.messages.append(message)

    def deliver(self) -> list[EmailMessage]:
        """Do what the worker does with everything that is waiting. Returns the new emails."""
        before = len(self.messages)
        with self._engine.connect() as conn:
            waiting = conn.execute(
                text(
                    "SELECT id, user_id, organization_id FROM emails WHERE status = 'queued' "
                    "ORDER BY created_at, recipient"
                )
            ).all()
        for row in waiting:
            send_email(*row, mailer=self, limits=get_rate_limiter())
        return self.messages[before:]


def link_in(message: EmailMessage) -> str:
    """The address behind the button. It must be the same in the text and in the HTML."""
    plain = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    (link,) = re.findall(r"https?://\S+", plain)
    assert f'href="{link}"' in html
    return link


def secret_in(message: EmailMessage) -> str:
    return link_in(message).partition("#")[2]


@pytest.fixture
def limits_on(monkeypatch) -> Iterator[redis.Redis]:
    """Switches the request limits on for this test, and forgets what others have counted.

    The app gives up on Redis after a quarter of a second, and then limits nothing. That is right
    for people, but a busy computer would make tests fail by chance. So here it waits longer.
    """
    settings = get_settings()
    assert settings.redis_url.endswith("/3"), "refusing to empty a Redis that is not for tests"
    monkeypatch.setattr(settings, "rate_limits", "on")
    monkeypatch.setattr(settings, "answer_cache_timeout_seconds", 10)
    get_rate_limiter.cache_clear()  # it has the old waiting time
    client = create_redis_client(settings)

    def forget() -> None:
        if keys := client.keys("limits:*"):
            client.delete(*keys)

    forget()
    yield client
    forget()
    client.close()
    get_rate_limiter.cache_clear()


@pytest.fixture
def mailbox(owner_engine: Engine, clean_db: None, monkeypatch) -> Mailbox:
    """Switches emails on for this test."""
    monkeypatch.setattr(get_settings(), "email_delivery", "smtp")
    return Mailbox(owner_engine)


@dataclass
class ApiUser:
    """A signed-in user with their own browser (cookie jar)."""

    id: UUID
    email: str
    http: TestClient
    people: dict[str, "ApiUser"] = field(repr=False)  # everybody in this test, by email

    def create_org(self, name: str) -> str:
        response = self.http.post("/api/v1/organizations", json={"name": name})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def invite(self, org_id: str, *emails: str, role: str = "member"):
        url = f"/api/v1/organizations/{org_id}/invitations"
        return self.http.post(url, json={"emails": emails, "role": role})

    def join_code(self, org_id: str) -> str:
        response = self.http.get(f"/api/v1/organizations/{org_id}/joining")
        assert response.status_code == 200, response.text
        return response.json()["organization_code"]

    def accept(self, secret: str, code: str):
        body = {"secret": secret, "organization_code": code}
        return self.http.post("/api/v1/invitations/accept", json=body)

    def add_member(self, org_id: str, email: str, role: str = "member"):
        """Invite somebody, who accepts at once: as in real life, only faster."""
        if role == "owner":
            # Nobody can be invited as an owner. They get this role when they are in.
            joined = self.add_member(org_id, email, "admin")
            url = f"/api/v1/organizations/{org_id}/members/{self.people[email].id}"
            assert self.http.patch(url, json={"role": "owner"}).status_code == 200
            return joined
        invited = self.invite(org_id, email, role=role)
        if invited.status_code != 201:
            return invited
        (result,) = invited.json()
        assert result["result"] == "invited", result
        return self.people[email].accept(result["secret"], self.join_code(org_id))


@pytest.fixture
def new_user(clean_db: None) -> Callable[[str], ApiUser]:
    """Factory: `new_user("alice")` registers alice@example.com and signs her in."""
    app = create_app()
    people: dict[str, ApiUser] = {}

    def make(name: str) -> ApiUser:
        http = TestClient(app)
        email = f"{name}@example.com"
        person = {"name": name.title(), "email": email, "password": PASSWORD}
        response = http.post("/api/v1/auth/register", json=person)
        assert response.status_code == 201, response.text
        body = response.json()
        http.headers["Authorization"] = f"Bearer {body['access_token']}"
        people[email] = ApiUser(UUID(body["user"]["id"]), email, http, people)
        return people[email]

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
