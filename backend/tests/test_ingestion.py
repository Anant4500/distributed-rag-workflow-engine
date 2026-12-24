from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError
from app.db.session import get_sessionmaker, tenant_session
from app.models import Role
from app.security.dependencies import OrgContext
from app.services import ingestion
from app.services.retrieval import search
from app.services.storage import DocumentStorage
from tests.pdf_files import make_pdf

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]


class FakeEmbedder:
    """Instant and predictable. `on_embed` lets a test act in the middle of a job."""

    max_tokens = 512

    def __init__(self, on_embed=lambda: None) -> None:
        self.on_embed = on_embed

    def count_tokens(self, value: str) -> int:
        return len(value.split())

    def embed(self, texts):
        self.on_embed()
        for value in texts:
            yield [float(len(value)), *([1.0] * 383)]


@pytest.fixture
def sent(monkeypatch) -> list[tuple[UUID, UUID]]:
    """Queue messages sent so far, as (organization, job)."""
    messages: list[tuple[UUID, UUID]] = []
    monkeypatch.setattr(ingestion, "send_job", lambda org, job: messages.append((org, job)))
    return messages


@pytest.fixture
def sql(owner_engine):
    """Run SQL as the owner, who sees all tenants. Returns the rows of a SELECT."""

    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.all() if result.returns_rows else result.rowcount

    return run


def _work(message, embedder=None, storage=None) -> None:
    ingestion.process_job(
        *message,
        storage or DocumentStorage(get_settings()),
        lambda: embedder or FakeEmbedder(),
    )


def _upload(user, org: str, content: bytes = b"Leave policy: 20 days.", name="policy.txt") -> str:
    response = user.http.post(
        f"/api/v1/organizations/{org}/documents", files={"file": (name, content)}
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "uploaded"
    return f"/api/v1/organizations/{org}/documents/{response.json()['id']}"


def _status(user, url: str) -> dict:
    return user.http.get(f"{url}/status").json()


def _make_overdue(sql) -> None:
    sql("UPDATE ingestion_jobs SET due_at = now() - interval '1 second'")


class _BrokenStorage:
    def get(self, key: str):
        raise ServiceUnavailableError("storage_unavailable", "down")


# --- Normal use -----------------------------------------------------------------------------------


def test_upload_is_processed_into_chunks_with_pages(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a, make_pdf("Page one", "Page two"), "a.pdf")
    assert len(sent) == 1
    _work(sent[0])
    status = _status(tenants.alice, url)
    assert (status["status"], status["chunk_count"], status["attempts"]) == ("ready", 2, 1)
    rows = sql("SELECT chunk_index, page_number, content FROM document_chunks ORDER BY chunk_index")
    assert [tuple(row) for row in rows] == [(0, 1, "Page one"), (1, 2, "Page two")]
    (version,) = sql("SELECT index_version FROM documents")[0]
    assert version == ingestion.index_version()


def test_the_title_is_embedded_but_not_stored(tenants, sent, sql) -> None:
    seen = []

    class Recording(FakeEmbedder):
        def embed(self, texts):
            seen.extend(texts)
            return super().embed(texts)

    text = "HX-200 - Manual\n\n" + "\n\n".join(f"Part {n}. " + "word " * 140 for n in range(3))
    _upload(tenants.alice, tenants.org_a, text.encode())
    _work(sent[0], Recording())
    stored = [row[0] for row in sql("SELECT content FROM document_chunks ORDER BY chunk_index")]
    assert len(stored) == 3
    assert seen == [stored[0], *(f"HX-200 - Manual\n\n{content}" for content in stored[1:])]


def test_outdated_document_can_be_processed_again(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a, b"Some text", "a.txt")
    _work(sent[0])
    current = tenants.alice.http.post(f"{url}/retry")  # nothing to improve
    assert (current.status_code, current.json()["code"]) == (409, "not_failed")
    assert tenants.alice.http.get(url).json()["is_outdated"] is False

    sql("UPDATE documents SET index_version = 'some-model|v0'")
    (listed,) = tenants.alice.http.get(url.rsplit("/", 1)[0]).json()["items"]
    assert (listed["status"], listed["is_outdated"]) == ("ready", True)
    queued = tenants.alice.http.post(f"{url}/retry")
    assert (queued.status_code, queued.json()["is_outdated"]) == (202, False)  # already waiting
    _work(sent[1])
    assert tenants.alice.http.get(url).json()["is_outdated"] is False
    status = _status(tenants.alice, url)
    assert (status["status"], status["chunk_count"]) == ("ready", 1)
    assert sql("SELECT index_version FROM documents")[0][0] == ingestion.index_version()


def test_failed_update_keeps_the_old_passages_usable(tenants, sent, sql) -> None:
    """Something that worked must not vanish because improving it failed, and not silently."""
    url = _upload(tenants.alice, tenants.org_a, b"Some text", "a.txt")
    _work(sent[0])
    before = sql("SELECT id, content FROM document_chunks")
    old = f"{get_settings().embedding_model}|v0"
    sql(f"UPDATE documents SET index_version = '{old}', external_ai_allowed = true")  # noqa: S608
    tenants.alice.http.post(f"{url}/retry")
    for _ in range(ingestion.MAX_ATTEMPTS):
        _work(sent[-1], storage=_BrokenStorage())
        _make_overdue(sql)
        ingestion.requeue_overdue_jobs()

    status = _status(tenants.alice, url)
    assert (status["status"], status["job_status"], status["chunk_count"]) == ("ready", "failed", 1)
    assert status["error"].startswith("Something went wrong")
    assert sql("SELECT id, content FROM document_chunks") == before
    assert sql("SELECT index_version, external_ai_allowed FROM documents") == [(old, True)]
    context = OrgContext(UUID(tenants.org_a), tenants.alice.id, Role.OWNER)
    with tenant_session(context.organization_id) as db:
        vector = next(FakeEmbedder().embed(["Some text"]))
        assert len(search(db, context, "Some text", vector, for_external_ai=False)) == 1

    assert tenants.alice.http.post(f"{url}/retry").status_code == 202  # and it can be repeated
    _work(sent[-1])
    status = _status(tenants.alice, url)
    assert (status["status"], status["error"]) == ("ready", None)


def test_unprocessable_document_fails_at_once_and_can_be_retried(tenants, sent) -> None:
    url = _upload(tenants.alice, tenants.org_a, make_pdf(""), "scan.pdf")
    _work(sent[0])
    document = tenants.alice.http.get(url).json()
    assert document["status"] == "failed"
    assert document["error"].startswith("No text was found")

    assert tenants.alice.http.post(f"{url}/retry").status_code == 202
    assert len(sent) == 2
    assert tenants.alice.http.get(url).json()["error"] is None
    again = tenants.alice.http.post(f"{url}/retry")  # already queued
    assert (again.status_code, again.json()["code"]) == (409, "not_failed")


def test_too_long_document_fails_cleanly(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a, b"word " * 10_000)
    _work(sent[0])
    assert tenants.alice.http.get(url).json()["error"] == "This document is too long to process."
    assert sql("SELECT count(*) FROM document_chunks")[0][0] == 0


# --- Duplicates, crashes and retries --------------------------------------------------------------


def test_duplicate_delivery_changes_nothing(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    for _ in range(3):
        _work(sent[0])
    before = sql("SELECT id FROM document_chunks")
    _work(sent[0])
    assert sql("SELECT id FROM document_chunks") == before
    assert _status(tenants.alice, url)["attempts"] == 1


def test_second_worker_ignores_a_job_in_progress(tenants, sent) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    inner = FakeEmbedder(on_embed=lambda: pytest.fail("second worker must not process"))
    _work(sent[0], FakeEmbedder(on_embed=lambda: _work(sent[0], inner)))
    assert _status(tenants.alice, url)["status"] == "ready"


def test_processing_again_replaces_chunks(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    _work(sent[0])
    before = sql("SELECT id FROM document_chunks")
    sql("UPDATE ingestion_jobs SET status = 'queued'")
    _work(sent[0])
    after = sql("SELECT id FROM document_chunks")
    assert len(after) == 1
    assert after != before
    assert _status(tenants.alice, url)["job_status"] == "succeeded"


def test_temporary_failure_is_retried_with_growing_delay_then_gives_up(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    waits = []
    for _ in range(2):
        _work(sent[-1], storage=_BrokenStorage())
        assert _status(tenants.alice, url)["job_status"] == "queued"
        waits.append(sql("SELECT due_at - now() FROM ingestion_jobs")[0][0])
        assert ingestion.requeue_overdue_jobs() == 0  # not yet
        _make_overdue(sql)
        assert ingestion.requeue_overdue_jobs() == 1
    assert timedelta(seconds=25) < waits[0] < timedelta(seconds=40)
    assert timedelta(seconds=110) < waits[1] < timedelta(seconds=155)
    _work(sent[-1], storage=_BrokenStorage())
    status = _status(tenants.alice, url)
    assert (status["status"], status["attempts"]) == ("failed", 3)
    assert "storage" not in status["error"]


def test_recovers_after_a_temporary_failure(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    _work(sent[0], storage=_BrokenStorage())
    _make_overdue(sql)
    ingestion.requeue_overdue_jobs()
    _work(sent[-1])
    assert _status(tenants.alice, url)["status"] == "ready"


def test_lost_message_is_sent_again(tenants, sent, sql) -> None:
    _upload(tenants.alice, tenants.org_a)
    sent.clear()  # Redis lost it
    _make_overdue(sql)
    assert ingestion.requeue_overdue_jobs() == 1
    assert len(sent) == 1
    assert ingestion.requeue_overdue_jobs() == 0  # not resent on every sweep


def test_job_that_keeps_killing_workers_is_given_up(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    sql("UPDATE ingestion_jobs SET attempts = 3, status = 'running'")
    _make_overdue(sql)
    ingestion.requeue_overdue_jobs()
    _work(sent[-1], FakeEmbedder(on_embed=lambda: pytest.fail("must not run again")))
    assert _status(tenants.alice, url)["status"] == "failed"


def test_slow_worker_cannot_overwrite_the_one_that_replaced_it(tenants, sent, sql) -> None:
    """Worker 1 stalls, is declared dead, worker 2 finishes; then worker 1 wakes up."""
    url = _upload(tenants.alice, tenants.org_a)
    after_takeover = []

    def stall() -> None:
        _make_overdue(sql)
        ingestion.requeue_overdue_jobs()
        _work(sent[-1])
        after_takeover.extend(sql("SELECT id FROM document_chunks"))

    _work(sent[0], FakeEmbedder(on_embed=stall))
    assert len(after_takeover) == 1
    assert sql("SELECT id FROM document_chunks") == after_takeover
    status = _status(tenants.alice, url)
    assert (status["status"], status["attempts"]) == ("ready", 2)


def test_heartbeat_extends_the_lease_and_notices_a_lost_job(
    tenants, sent, sql, monkeypatch
) -> None:
    monkeypatch.setattr(ingestion, "HEARTBEAT_SECONDS", 0)
    _upload(tenants.alice, tenants.org_a)
    claim = ingestion._claim(*sent[0])
    _make_overdue(sql)
    claim.heartbeat()
    assert sql("SELECT due_at > now() + interval '1 minute' FROM ingestion_jobs")[0][0]
    sql("UPDATE ingestion_jobs SET status = 'queued'")
    with pytest.raises(ingestion.JobLostError):
        claim.heartbeat()


def test_document_deleted_while_processing(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    _work(sent[0], FakeEmbedder(on_embed=lambda: tenants.alice.http.delete(url)))
    assert tenants.alice.http.get(url).status_code == 404
    assert sql("SELECT count(*) FROM document_chunks")[0][0] == 0
    _work(sent[0])  # a late message for the deleted job is harmless


def test_upload_succeeds_while_the_queue_is_down(tenants, monkeypatch) -> None:
    from worker.celery_app import celery_app

    def down(*_args, **_kwargs):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(celery_app, "send_task", down)
    url = _upload(tenants.alice, tenants.org_a)
    assert _status(tenants.alice, url)["job_status"] == "queued"


# --- Access ---------------------------------------------------------------------------------------


def test_editors_retry_every_document_and_members_none(new_user, sent) -> None:
    owner, editor, member = new_user("owner"), new_user("editor"), new_user("member")
    org = owner.create_org("Acme")
    owner.add_member(org, editor.email, "editor")
    owner.add_member(org, member.email)
    owners = _upload(owner, org, make_pdf(""), "o.pdf")
    editors = _upload(editor, org, make_pdf("", ""), "e.pdf")
    for message in list(sent):
        _work(message)
    assert member.http.post(f"{owners}/retry").status_code == 403
    assert editor.http.post(f"{owners}/retry").status_code == 202
    assert owner.http.post(f"{editors}/retry").status_code == 202


def test_other_tenant_cannot_see_or_retry(tenants, sent) -> None:
    url = _upload(tenants.alice, tenants.org_a, make_pdf(""), "a.pdf")
    _work(sent[0])
    through_own_org = url.replace(tenants.org_a, tenants.org_b)
    for target in (url, through_own_org):
        assert tenants.bob.http.get(f"{target}/status").status_code == 404
        assert tenants.bob.http.post(f"{target}/retry").status_code == 404


def test_message_naming_the_wrong_tenant_does_nothing(tenants, sent, sql) -> None:
    _upload(tenants.alice, tenants.org_a)
    _work((UUID(tenants.org_b), sent[0][1]))
    assert sql("SELECT status, attempts FROM ingestion_jobs") == [("queued", 0)]


def test_database_isolates_chunks_and_jobs(tenants, sent, sql) -> None:
    url = _upload(tenants.alice, tenants.org_a)
    _work(sent[0])
    for table in ("document_chunks", "ingestion_jobs"):
        with get_sessionmaker()() as db:
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        with tenant_session(UUID(tenants.org_b)) as db:
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
            assert db.execute(text(f"DELETE FROM {table}")).rowcount == 0

    insert = text(
        "INSERT INTO document_chunks (id, organization_id, document_id, chunk_index, content, "
        "embedding) VALUES (:id, :org, :document, 99, 'planted', array_fill(1, ARRAY[384])::vector)"
    )
    document = url.rsplit("/", 1)[1]
    # As Org B, neither claiming Org A's row nor pointing Org B's own row at Org A's document.
    for org, error in ((tenants.org_a, "row-level"), (tenants.org_b, "foreign key")):
        with tenant_session(UUID(tenants.org_b)) as db, pytest.raises(DBAPIError, match=error):
            db.execute(insert, {"id": uuid4(), "org": org, "document": document})


def test_sweep_function_is_not_public(sql) -> None:
    (allowed,) = sql(
        "SELECT count(*) FROM pg_proc, aclexplode(proacl) AS acl "
        "WHERE proname = 'app_requeue_overdue_jobs' AND acl.grantee = 0"
    )[0]
    assert allowed == 0


# --- The real model -------------------------------------------------------------------------------


def test_real_model_finds_the_right_chunk(tenants, sent) -> None:
    from app.services.embeddings import get_embedder

    embedder = get_embedder()
    assert embedder.count_tokens("कर्मचारी वार्षिक अवकाश ले सकते हैं। " * 40) > embedder.max_tokens
    for name, content in {
        "leave.txt": b"Employees get twenty days of paid vacation every year.",
        "coffee.txt": b"The coffee machine is cleaned on Fridays.",
    }.items():
        _upload(tenants.alice, tenants.org_a, content, name)
    for message in list(sent):
        ingestion.process_job(*message, DocumentStorage(get_settings()), get_embedder)
    asked = "How much holiday do I have?"
    question = next(embedder.embed([asked]))
    context = OrgContext(UUID(tenants.org_a), tenants.alice.id, Role.OWNER)
    with tenant_session(context.organization_id) as db:
        best, *others = search(db, context, asked, question, for_external_ai=False)
    assert "vacation" in best.content
    assert others == []  # the coffee machine is below the similarity limit
