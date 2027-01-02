"""What one organization, and the whole app, may use. See ADR 0015."""

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.db.session import get_sessionmaker
from app.llm import get_llm, get_second_llm
from app.llm.fake import FakeProvider
from app.models import Role
from app.security.dependencies import OrgContext
from app.services import chat as chat_service
from app.services import ingestion
from app.services.answer_cache import get_answer_cache
from app.services.budgets import AI_BUDGET_MESSAGE, check_space_for, is_ai_budget_used_up
from app.services.embeddings import get_embedder
from app.services.rate_limits import DAY, Limit
from app.services.storage import DocumentStorage
from app.workflows import runs
from tests.fakes import SpyLLM, WordEmbedder

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]

LEAVE = "Employees get twenty days of paid leave every year"
QUESTION = "How many days of paid leave do employees get every year?"
OTHER_QUESTIONS = [
    "Do employees get paid leave every year?",
    "What paid leave do employees get?",
    "Is there paid leave for employees every year?",
]


class NamedSpy(SpyLLM):
    """An external model that is called like a real provider, because each has its own number."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name, self.model = name, f"{name}-1"


@pytest.fixture
def use(tenants):
    """Choose the models. Returns the first one."""
    overrides = tenants.alice.http.app.dependency_overrides
    overrides[get_embedder] = WordEmbedder

    def choose(llm, second=None):
        overrides[get_llm] = lambda: llm
        overrides[get_second_llm] = lambda: second
        return llm

    yield choose
    overrides.clear()


@pytest.fixture
def add_document(monkeypatch):
    def add(user, org: str, content: str = LEAVE) -> str:
        jobs = []
        monkeypatch.setattr(ingestion, "send_job", lambda *message: jobs.append(message))
        url = f"/api/v1/organizations/{org}/documents"
        response = user.http.post(url, files={"file": ("policy.txt", content.encode())})
        assert response.status_code == 201, response.text
        ingestion.process_job(*jobs[0], DocumentStorage(get_settings()), WordEmbedder)
        document_id = response.json()["id"]
        allowed = user.http.put(f"{url}/{document_id}/external-ai", json={"allowed": True})
        assert allowed.status_code == 200
        return document_id

    return add


@pytest.fixture
def budget(monkeypatch):
    def change(**values) -> None:
        for name, value in values.items():
            monkeypatch.setattr(get_settings(), name, value)

    return change


def _ask(user, org: str, question: str = QUESTION):
    chats = f"/api/v1/organizations/{org}/conversations"
    chat = user.http.post(chats, json={"title": "Leave"}).json()["id"]
    return user.http.post(f"{chats}/{chat}/messages", json={"question": question})


def _is_used_up(response) -> bool:
    if response.status_code != 429:
        return False
    assert response.json() == {"detail": AI_BUDGET_MESSAGE, "code": "ai_budget_reached"}
    assert 1 <= int(response.headers["Retry-After"]) <= DAY + 1
    return True


# --- AI requests of one organization --------------------------------------------------------------


def test_questions_use_up_the_budget(tenants, use, add_document, budget, sql) -> None:
    spy = use(SpyLLM())
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.bob, tenants.org_b)
    budget(ai_requests_per_day=2)
    assert _ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[0]).status_code == 201
    spy.error = "model_unavailable"  # a request that fails was sent as well
    assert _ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[1]).status_code == 503
    spy.error = None

    assert _is_used_up(_ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[2]))
    assert len(spy.requests) == 2
    assert sql("SELECT count(*) AS n FROM messages")[0]["n"] == 2  # only those of the first one
    log = sql("SELECT * FROM usage_logs ORDER BY created_at")[-1]
    assert (log["outcome"], log["error_code"], log["model_ms"]) == (
        "error",
        "ai_budget_reached",
        None,  # so it does not count as a request itself
    )
    # What needs no model still works, and another organization has its own budget.
    assert _ask(tenants.alice, tenants.org_a, "Unrelated words entirely").status_code == 201
    assert _ask(tenants.bob, tenants.org_b).status_code == 201

    # The next day
    sql("UPDATE usage_logs SET created_at = created_at - interval '1 day'")
    assert _ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[2]).status_code == 201


def test_reused_answers_need_no_budget(tenants, use, add_document, budget) -> None:
    spy = use(SpyLLM())
    add_document(tenants.alice, tenants.org_a)
    budget(ai_requests_per_day=1, answer_cache="exact")
    get_answer_cache().clear(tenants.org_a)
    for _ in range(3):
        assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert len(spy.requests) == 1
    assert _is_used_up(_ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[0]))


def test_no_budget_for_real_ai_at_all(tenants, use, add_document, budget) -> None:
    spy = use(SpyLLM())
    add_document(tenants.alice, tenants.org_a)
    budget(ai_requests_per_day=0)
    assert _is_used_up(_ask(tenants.alice, tenants.org_a))
    assert spy.requests == []
    use(FakeProvider())  # the test mode sends nothing, so it needs none
    assert _ask(tenants.alice, tenants.org_a).status_code == 201


def test_second_check_counts_and_is_left_out_without_budget(
    tenants, use, add_document, budget, sql
) -> None:
    spy = use(SpyLLM())
    add_document(tenants.alice, tenants.org_a)
    budget(answer_check="on", ai_requests_per_day=3)
    # Two requests each: the answer and its check. For the second answer, only one is left.
    for question in OTHER_QUESTIONS[:2]:
        response = _ask(tenants.alice, tenants.org_a, question)
        assert response.status_code == 201
    assert response.json()[1]["author"]["check_failed"] is True  # and the chat says so
    assert len(spy.requests) == 3
    last = sql("SELECT * FROM usage_logs ORDER BY created_at")[-1]
    assert (last["check_result"], last["check_ms"]) == ("failed", None)
    assert _is_used_up(_ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[2]))


def test_consent_is_still_checked_after_the_budget(
    tenants, use, add_document, monkeypatch, sql
) -> None:
    """Whatever happens while the budget is counted: consent has the last word."""
    spy = use(SpyLLM())
    add_document(tenants.alice, tenants.org_a)
    real = chat_service.take_ai_request

    def slow(*arguments, **options) -> None:
        real(*arguments, **options)
        sql("UPDATE documents SET external_ai_allowed = false")

    monkeypatch.setattr(chat_service, "take_ai_request", slow)
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert spy.requests == []


# --- Workflows ------------------------------------------------------------------------------------


@pytest.fixture
def summarize(monkeypatch, tenants):
    """Start a workflow. `work` lets the worker do it."""
    sent = []
    monkeypatch.setattr(runs, "send_run", lambda *message: sent.append(message))

    def start(user, org, document_id):
        url = f"/api/v1/organizations/{org}/workflows/summarize/runs"
        return user.http.post(url, json={"document_id": document_id})

    def work(llm) -> None:
        settings = get_settings()
        runs.execute_run(*sent[-1], llm=llm, settings=settings, load_embedder=WordEmbedder)

    start.work = work
    return start


def test_workflows_use_the_same_budget(tenants, use, add_document, budget, summarize, sql) -> None:
    spy = use(SpyLLM())
    document = add_document(tenants.alice, tenants.org_a)
    budget(ai_requests_per_day=2)
    assert summarize(tenants.alice, tenants.org_a, document).status_code == 201
    summarize.work(spy)
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert _is_used_up(_ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[0]))
    assert _is_used_up(summarize(tenants.alice, tenants.org_a, document))
    assert sql("SELECT count(*) AS n FROM workflow_runs")[0]["n"] == 1
    sql("UPDATE workflow_steps SET created_at = created_at - interval '1 day'")
    assert summarize(tenants.alice, tenants.org_a, document).status_code == 201


def test_budget_is_used_up_while_a_workflow_waits(
    tenants, use, add_document, budget, summarize
) -> None:
    spy = use(SpyLLM())
    document = add_document(tenants.alice, tenants.org_a)
    budget(ai_requests_per_day=1)
    started = summarize(tenants.alice, tenants.org_a, document)
    assert started.status_code == 201
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    summarize.work(spy)
    url = f"/api/v1/organizations/{tenants.org_a}/workflow-runs/{started.json()['id']}"
    run = tenants.alice.http.get(url).json()
    assert (run["status"], run["error"]) == ("failed", AI_BUDGET_MESSAGE)
    assert run["steps"][-1]["provider"] is None  # nothing was sent
    assert len(spy.requests) == 1


def test_each_organization_is_counted_alone_even_without_row_level_security(
    tenants, use, add_document, budget, summarize, owner_engine
) -> None:
    """The owner of the tables sees all tenants, so here only our own filters protect."""
    spy = use(SpyLLM())
    document = add_document(tenants.alice, tenants.org_a)
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert summarize(tenants.alice, tenants.org_a, document).status_code == 201
    summarize.work(spy)
    budget(ai_requests_per_day=1, max_documents_per_organization=1)
    alice = OrgContext(UUID(tenants.org_a), tenants.alice.id, Role.OWNER)
    bob = OrgContext(UUID(tenants.org_b), tenants.bob.id, Role.OWNER)
    with Session(owner_engine) as db:
        assert is_ai_budget_used_up(db, alice)
        assert not is_ai_budget_used_up(db, bob)
        check_space_for(db, bob, 1)
        with pytest.raises(ConflictError):
            check_space_for(db, alice, 1)


# --- The whole app --------------------------------------------------------------------------------


@pytest.fixture
def app_budget(limits_on, budget):
    """The app's own count for each provider, which is in Redis."""
    budget(
        limit_questions_per_minute=100,
        llm_requests_per_day=2,
        groq_requests_per_day=1,
    )
    return limits_on


def test_all_organizations_share_one_number(tenants, use, add_document, app_budget) -> None:
    gemini = use(NamedSpy("gemini"))
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.bob, tenants.org_b)
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert _ask(tenants.bob, tenants.org_b).status_code == 201
    refused = _ask(tenants.alice, tenants.org_a, OTHER_QUESTIONS[0])
    assert (refused.status_code, refused.json()["code"]) == (503, "model_quota_exceeded")
    assert len(gemini.requests) == 2


def test_the_backup_has_its_own_number(tenants, use, add_document, app_budget, sql) -> None:
    gemini, groq = NamedSpy("gemini"), NamedSpy("groq")
    use(gemini, second=groq)
    add_document(tenants.alice, tenants.org_a)
    codes = [
        _ask(tenants.alice, tenants.org_a, question).status_code
        for question in (QUESTION, *OTHER_QUESTIONS)
    ]
    assert codes == [201, 201, 201, 503]
    assert (len(gemini.requests), len(groq.requests)) == (2, 1)
    # A request that our own limit refused did not take place, so it is not counted as one.
    asked = sql("SELECT provider FROM usage_logs WHERE model_ms IS NOT NULL ORDER BY created_at")
    assert [row["provider"] for row in asked] == ["gemini", "gemini", "groq"]


def test_nothing_is_counted_if_nothing_is_sent(
    tenants, use, add_document, app_budget, monkeypatch
) -> None:
    use(NamedSpy("gemini"))
    add_document(tenants.alice, tenants.org_a)
    assert _ask(tenants.alice, tenants.org_a, "Unrelated words entirely").status_code == 201
    assert app_budget.zcard(Limit("ai-request", "gemini", 2, DAY).key) == 0
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert app_budget.zcard(Limit("ai-request", "gemini", 2, DAY).key) == 1


# --- Documents and storage ------------------------------------------------------------------------


@pytest.fixture
def upload(monkeypatch):
    monkeypatch.setattr(ingestion, "send_job", lambda *message: None)

    def send(user, org: str, content: bytes):
        url = f"/api/v1/organizations/{org}/documents"
        return user.http.post(url, files={"file": ("a.txt", content)})

    return send


def test_number_of_documents(tenants, upload, budget, bucket) -> None:
    budget(max_documents_per_organization=2)
    alice, url = tenants.alice, f"/api/v1/organizations/{tenants.org_a}/documents"
    first = upload(alice, tenants.org_a, b"one")
    assert (first.status_code, upload(alice, tenants.org_a, b"two").status_code) == (201, 201)
    stored = bucket.list_objects_v2(Bucket=get_settings().s3_bucket)["KeyCount"]

    refused = upload(alice, tenants.org_a, b"three")
    assert (refused.status_code, refused.json()["code"]) == (409, "too_many_documents")
    assert "at most 2 documents" in refused.json()["detail"]
    assert alice.http.get(url).json()["total"] == 2
    assert bucket.list_objects_v2(Bucket=get_settings().s3_bucket)["KeyCount"] == stored
    assert upload(tenants.bob, tenants.org_b, b"three").status_code == 201

    assert alice.http.delete(f"{url}/{first.json()['id']}").status_code == 204
    assert upload(alice, tenants.org_a, b"three").status_code == 201


def test_storage(tenants, upload, budget, sql) -> None:
    budget(max_storage_mb_per_organization=1)
    assert upload(tenants.alice, tenants.org_a, b"one").status_code == 201
    sql("UPDATE documents SET size_bytes = 1024 * 1024 - 5")
    refused = upload(tenants.alice, tenants.org_a, b"123456")
    assert (refused.status_code, refused.json()["code"]) == (409, "storage_full")
    assert "at most 1 MB" in refused.json()["detail"]
    assert upload(tenants.bob, tenants.org_b, b"123456").status_code == 201
    assert upload(tenants.alice, tenants.org_a, b"12345").status_code == 201  # exactly full


def test_all_organizations_share_one_disk(tenants, upload, budget, sql, bucket, caplog) -> None:
    """Each may be far from its own limit: somebody can simply create more of them."""
    budget(max_storage_mb_total=1)
    first = upload(tenants.alice, tenants.org_a, b"one")
    assert first.status_code == 201
    sql("UPDATE documents SET size_bytes = 1024 * 1024 - 5")
    stored = bucket.list_objects_v2(Bucket=get_settings().s3_bucket)["KeyCount"]

    refused = upload(tenants.bob, tenants.org_b, b"123456")
    assert (refused.status_code, refused.json()["code"]) == (409, "app_storage_full")
    assert "person who runs it" in refused.json()["detail"]
    assert not any(character.isdigit() for character in refused.json()["detail"])  # no numbers
    assert "storage of the whole app is full" in caplog.text
    assert bucket.list_objects_v2(Bucket=get_settings().s3_bucket)["KeyCount"] == stored
    assert upload(tenants.bob, tenants.org_b, b"12345").status_code == 201  # exactly full

    # There is room again as soon as somebody deletes something.
    url = f"/api/v1/organizations/{tenants.org_a}/documents/{first.json()['id']}"
    assert tenants.alice.http.delete(url).status_code == 204
    assert upload(tenants.bob, tenants.org_b, b"123456").status_code == 201


def test_the_total_tells_nothing_else(tenants, upload, bucket, sql) -> None:
    """The function looks past row-level security, so it must return only this one number."""
    assert upload(tenants.alice, tenants.org_a, b"12345").status_code == 201
    assert upload(tenants.bob, tenants.org_b, b"123").status_code == 201
    with get_sessionmaker()() as db:  # nobody in particular
        assert db.scalar(text("SELECT app_stored_bytes()")) == 8
        assert db.scalars(text("SELECT id FROM documents")).all() == []
    (function,) = sql(
        "SELECT prosecdef, proconfig, has_function_privilege('public', oid, 'execute') "
        "AS is_public FROM pg_proc WHERE proname = 'app_stored_bytes'"
    )
    assert function["prosecdef"] and not function["is_public"]
    assert function["proconfig"] == ["search_path=pg_catalog, public, pg_temp"]
