from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_sessionmaker, tenant_session
from app.llm import get_llm
from app.models import Role
from app.security.dependencies import OrgContext
from app.services import ingestion
from app.services.chat import NOT_SUPPORTED_ANSWER
from app.services.embeddings import get_embedder
from app.services.retrieval import search
from app.services.storage import DocumentStorage
from tests.fakes import SpyLLM, WordEmbedder

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]

LEAVE = "Employees get twenty days of paid leave every year"
QUESTION = "How many days of paid leave do employees get every year?"


@pytest.fixture
def sql(owner_engine):
    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def use_llm(tenants):
    """Choose the model the API talks to. By default the app's own fake provider."""
    overrides = tenants.alice.http.app.dependency_overrides
    overrides[get_embedder] = WordEmbedder

    def use(llm):
        overrides[get_llm] = lambda: llm
        return llm

    yield use
    overrides.clear()


@pytest.fixture
def spy(use_llm) -> SpyLLM:
    return use_llm(SpyLLM())


def _org(org: str) -> str:
    return f"/api/v1/organizations/{org}"


@pytest.fixture
def add_document(monkeypatch):
    """Upload and fully process a document; returns its URL."""

    def add(user, org: str, content: str = LEAVE, *, name="policy.txt", allow=False) -> str:
        sent = []
        monkeypatch.setattr(ingestion, "send_job", lambda *message: sent.append(message))
        response = user.http.post(
            f"{_org(org)}/documents", files={"file": (name, content.encode())}
        )
        assert response.status_code == 201, response.text
        ingestion.process_job(*sent[0], DocumentStorage(get_settings()), WordEmbedder)
        url = f"{_org(org)}/documents/{response.json()['id']}"
        if allow:
            assert _set_consent(user, url, True).status_code == 200
        return url

    return add


def _set_consent(user, url: str, allowed: bool):
    return user.http.put(f"{url}/external-ai", json={"allowed": allowed})


def _conversation(user, org: str) -> str:
    response = user.http.post(f"{_org(org)}/conversations", json={"title": "Leave"})
    assert response.status_code == 201, response.text
    return f"{_org(org)}/conversations/{response.json()['id']}/messages"


def _ask(user, org: str, question: str = QUESTION, url: str | None = None):
    return user.http.post(url or _conversation(user, org), json={"question": question})


# --- Consent: nothing leaves without it -----------------------------------------------------------


def test_documents_are_private_by_default(tenants, spy, add_document, sql) -> None:
    url = add_document(tenants.alice, tenants.org_a)
    assert tenants.alice.http.get(url).json()["external_ai_allowed"] is False
    answer = _ask(tenants.alice, tenants.org_a).json()[1]
    assert answer["content"] == NOT_SUPPORTED_ANSWER
    assert spy.requests == []  # not even the question was sent
    (log,) = sql("SELECT outcome, prompt_tokens, retrieved FROM usage_logs")
    assert dict(log) == {"outcome": "no_evidence", "prompt_tokens": None, "retrieved": []}


def test_only_consented_documents_reach_an_external_model(tenants, spy, add_document) -> None:
    add_document(tenants.alice, tenants.org_a, LEAVE + ". SECRET-SALARY", name="secret.txt")
    add_document(tenants.alice, tenants.org_a, LEAVE + ". Public handbook", allow=True)
    response = _ask(tenants.alice, tenants.org_a)
    assert "Public handbook" in spy.everything_sent
    assert "SECRET-SALARY" not in spy.everything_sent
    assert [c["filename"] for c in response.json()[1]["citations"]] == ["policy.txt"]


def test_prompt_contains_no_identities(tenants, spy, add_document) -> None:
    add_document(tenants.alice, tenants.org_a, name="Anna-contract.txt", allow=True)
    _ask(tenants.alice, tenants.org_a)
    for private in ("alice", "Org A", "Anna-contract", tenants.org_a, str(tenants.alice.id)):
        assert private not in spy.everything_sent


def test_withdrawing_consent_works_at_once_even_in_an_old_chat(tenants, spy, add_document) -> None:
    url = add_document(tenants.alice, tenants.org_a, LEAVE + ". SECRET-PLAN", allow=True)
    spy.answer = "The plan is SECRET-PLAN [1]."
    chat = _conversation(tenants.alice, tenants.org_a)
    assert "SECRET-PLAN" in _ask(tenants.alice, tenants.org_a, url=chat).json()[1]["content"]

    _set_consent(tenants.alice, url, False)
    spy.requests.clear()
    add_document(tenants.alice, tenants.org_a, LEAVE + ". Other", name="b.txt", allow=True)
    _ask(tenants.alice, tenants.org_a, url=chat)
    assert len(spy.requests) == 1
    assert "SECRET-PLAN" not in spy.everything_sent  # neither the document nor the old answer


def test_local_model_may_use_every_document(tenants, use_llm, add_document) -> None:
    spy = use_llm(SpyLLM(is_external=False))
    add_document(tenants.alice, tenants.org_a)
    assert _ask(tenants.alice, tenants.org_a).json()[1]["content"] == "Twenty days [1]."
    assert LEAVE in spy.everything_sent


def test_only_owners_and_admins_change_consent(new_user, add_document) -> None:
    owner, admin, member = new_user("owner"), new_user("admin"), new_user("member")
    org = owner.create_org("Acme")
    owner.add_member(org, admin.email, "admin")
    owner.add_member(org, member.email)
    own_upload = add_document(member, org)

    for allowed in (True, False):
        refused = _set_consent(member, own_upload, allowed)  # even for the member's own document
        assert (refused.status_code, refused.json()["code"]) == (403, "insufficient_role")
    assert member.http.get(own_upload).json()["external_ai_allowed"] is False
    assert _set_consent(admin, own_upload, True).json()["external_ai_allowed"] is True
    assert _set_consent(owner, own_upload, False).json()["external_ai_allowed"] is False


def test_consent_cannot_be_given_while_uploading(tenants, monkeypatch) -> None:
    monkeypatch.setattr(ingestion, "send_job", lambda *_: None)
    response = tenants.alice.http.post(
        f"{_org(tenants.org_a)}/documents",
        files={"file": ("a.txt", b"text")},
        data={"external_ai_allowed": "true", "allowed": "true"},
    )
    assert response.json()["external_ai_allowed"] is False


def test_every_consent_change_is_audited(tenants, add_document, sql) -> None:
    url = add_document(tenants.alice, tenants.org_a)
    for allowed in (True, True, False):  # the repeated one changes nothing
        _set_consent(tenants.alice, url, allowed)
    rows = sql(
        "SELECT action, actor_id FROM audit_logs WHERE action LIKE '%external_ai%' "
        "ORDER BY created_at"
    )
    assert [row["action"] for row in rows] == [
        "document.external_ai_allowed",
        "document.external_ai_forbidden",
    ]
    assert {row["actor_id"] for row in rows} == {tenants.alice.id}


def test_other_tenant_cannot_change_consent(tenants, add_document) -> None:
    url = add_document(tenants.alice, tenants.org_a)
    assert _set_consent(tenants.bob, url, True).status_code == 404
    through_own_org = url.replace(tenants.org_a, tenants.org_b)
    assert _set_consent(tenants.bob, through_own_org, True).status_code == 404
    assert tenants.alice.http.get(url).json()["external_ai_allowed"] is False


def test_ai_info_reports_excluded_documents(tenants, spy, add_document) -> None:
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.alice, tenants.org_a, "Other text", name="b.txt", allow=True)
    info = tenants.alice.http.get(f"{_org(tenants.org_a)}/ai-info").json()
    assert (info["is_external"], info["is_free_tier"]) == (True, True)
    assert (info["searchable_documents"], info["excluded_documents"]) == (1, 1)


# --- Answers --------------------------------------------------------------------------------------


def test_answer_with_citation_and_usage(tenants, spy, add_document, sql, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "llm_input_price_per_million", Decimal("0.75"))
    monkeypatch.setattr(get_settings(), "llm_output_price_per_million", Decimal("3.75"))
    add_document(tenants.alice, tenants.org_a, allow=True)
    chat = _conversation(tenants.alice, tenants.org_a)
    question, answer = _ask(tenants.alice, tenants.org_a, url=chat).json()
    assert (question["role"], question["content"]) == ("user", QUESTION)
    assert answer["content"] == "Twenty days [1]."
    (citation,) = answer["citations"]
    assert (citation["number"], citation["snippet"]) == (1, LEAVE)
    assert tenants.alice.http.get(chat).json() == [question, answer]

    (log,) = sql("SELECT * FROM usage_logs")
    assert (log["outcome"], log["provider"], log["model"]) == ("answered", "spy", "spy-1")
    assert (log["prompt_tokens"], log["completion_tokens"]) == (1000, 100)
    assert log["estimated_cost_usd"] == Decimal("0.001125")  # 1000*0.75/1M + 100*3.75/1M
    assert len(log["retrieved"]) == 1
    assert log["request_id"]
    assert QUESTION not in str(dict(log))


def test_unrelated_question_is_not_sent(tenants, spy, add_document) -> None:
    add_document(tenants.alice, tenants.org_a, allow=True)
    answer = _ask(tenants.alice, tenants.org_a, "What is the capital of France?").json()[1]
    assert answer["content"] == NOT_SUPPORTED_ANSWER
    assert spy.requests == []


@pytest.mark.parametrize("reply", ["NOT_FOUND", "Trust me, it is 99 days.", "It is 99 days [5]."])
def test_ungrounded_answers_are_never_shown(tenants, spy, add_document, sql, reply) -> None:
    spy.answer = reply
    add_document(tenants.alice, tenants.org_a, allow=True)
    answer = _ask(tenants.alice, tenants.org_a).json()[1]
    assert (answer["content"], answer["citations"]) == (NOT_SUPPORTED_ANSWER, [])
    (log,) = sql("SELECT outcome, prompt_tokens, estimated_cost_usd FROM usage_logs")
    assert tuple(log.values()) == ("unsupported", 1000, None)  # no prices set: cost unknown


def test_failed_model_call_stores_no_messages_but_is_logged(
    tenants, spy, add_document, sql
) -> None:
    spy.error = "model_quota_exceeded"
    add_document(tenants.alice, tenants.org_a, allow=True)
    chat = _conversation(tenants.alice, tenants.org_a)
    response = _ask(tenants.alice, tenants.org_a, url=chat)
    assert (response.status_code, response.json()["code"]) == (503, "model_quota_exceeded")
    assert tenants.alice.http.get(chat).json() == []
    (log,) = sql("SELECT outcome, error_code FROM usage_logs")
    assert tuple(log.values()) == ("error", "model_quota_exceeded")


def test_deleted_document_disappears_from_old_citations(tenants, spy, add_document) -> None:
    url = add_document(tenants.alice, tenants.org_a, allow=True)
    chat = _conversation(tenants.alice, tenants.org_a)
    _ask(tenants.alice, tenants.org_a, url=chat)
    tenants.alice.http.delete(url)
    (citation,) = tenants.alice.http.get(chat).json()[1]["citations"]
    assert (citation["filename"], citation["snippet"]) == (None, None)


def test_default_fake_provider_works_end_to_end(tenants, use_llm, add_document) -> None:
    add_document(tenants.alice, tenants.org_a)
    info = tenants.alice.http.get(f"{_org(tenants.org_a)}/ai-info").json()
    assert (info["provider"], info["is_external"], info["is_free_tier"]) == ("fake", False, False)
    answer = _ask(tenants.alice, tenants.org_a).json()[1]
    assert answer["content"].startswith("(Test mode")
    assert len(answer["citations"]) == 1


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])
def test_invalid_questions(tenants, spy, question) -> None:
    assert _ask(tenants.alice, tenants.org_a, question).status_code == 422


# --- Isolation ------------------------------------------------------------------------------------


def test_answers_never_use_another_tenants_documents(tenants, spy, add_document) -> None:
    add_document(tenants.alice, tenants.org_a, LEAVE + " ORG-A-SECRET", allow=True)
    answer = _ask(tenants.bob, tenants.org_b).json()[1]
    assert answer["content"] == NOT_SUPPORTED_ANSWER
    add_document(tenants.bob, tenants.org_b, LEAVE, allow=True)
    _ask(tenants.bob, tenants.org_b)
    assert len(spy.requests) == 1
    assert "ORG-A-SECRET" not in spy.everything_sent


def test_chats_are_private_to_their_owner(new_user, use_llm_for, add_document) -> None:
    owner, member = new_user("owner"), new_user("member")
    org = owner.create_org("Acme")
    owner.add_member(org, member.email)
    use_llm_for(owner, SpyLLM())
    chat = _conversation(member, org)
    _ask(member, org, url=chat)
    assert owner.http.get(chat).status_code == 404
    assert _ask(owner, org, url=chat).status_code == 404
    assert owner.http.get(f"{_org(org)}/conversations").json() == []
    assert len(member.http.get(f"{_org(org)}/conversations").json()) == 1


@pytest.fixture
def use_llm_for():
    apps = []

    def use(user, llm) -> None:
        user.http.app.dependency_overrides.update(
            {get_llm: lambda: llm, get_embedder: WordEmbedder}
        )
        apps.append(user.http.app)

    yield use
    for app in apps:
        app.dependency_overrides.clear()


def test_database_isolates_chats_and_usage(tenants, spy, add_document, sql) -> None:
    add_document(tenants.alice, tenants.org_a, allow=True)
    _ask(tenants.alice, tenants.org_a)
    org_a, org_b = UUID(tenants.org_a), UUID(tenants.org_b)
    alice, bob = tenants.alice.id, tenants.bob.id

    def visible(table: str, organization_id: UUID, user_id: UUID | None) -> int:
        with tenant_session(organization_id, user_id) as db:
            return db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()

    for table, total in (("conversations", 1), ("messages", 2)):
        assert visible(table, org_a, alice) == total
        assert visible(table, org_a, bob) == 0  # right organization, other person
        assert visible(table, org_b, alice) == 0
        assert visible(table, org_a, None) == 0
    assert visible("usage_logs", org_a, None) == 1
    assert visible("usage_logs", org_b, bob) == 0


def test_small_tenant_is_found_behind_a_large_one(tenants, sql) -> None:
    """The vector index covers all tenants. Here 500 chunks of Org B are closer than Org A's."""
    for org, count, second in ((tenants.org_b, 500, 0.0), (tenants.org_a, 3, 0.5)):
        document = uuid4()
        sql(
            "INSERT INTO documents (id, organization_id, storage_key, filename, mime_type, "
            "size_bytes, checksum, status, index_version) VALUES (:id, :org, :key, 'f', 'm', 1, "
            "'c', 'ready', :version)",
            id=document,
            org=org,
            key=str(document),
            version=ingestion.index_version(),
        )
        sql(
            "INSERT INTO document_chunks (id, organization_id, document_id, chunk_index, content, "
            "embedding) SELECT gen_random_uuid(), :org, :doc, n, 'text', "
            "(ARRAY[1, :second, n * 0.00001] || array_fill(0, ARRAY[381]))::vector "
            "FROM generate_series(1, :count) AS n",
            org=org,
            doc=document,
            second=second,
            count=count,
        )
    context = OrgContext(UUID(tenants.org_a), tenants.alice.id, Role.OWNER)
    query = [1.0] + [0.0] * 383
    with tenant_session(context.organization_id) as db:
        # Make PostgreSQL use the vector index even though these tables are small.
        for option in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
            db.execute(text(f"SET LOCAL {option} = off"))
        plan = db.execute(
            text(
                "EXPLAIN SELECT id FROM document_chunks ORDER BY embedding <=> :q ::vector LIMIT 5"
            ),
            {"q": str(query)},
        ).scalars()
        assert "ix_document_chunks_embedding" in "".join(plan)
        assert len(search(db, context, query, for_external_ai=False)) == 3


def test_chunks_of_another_embedding_model_are_ignored(tenants, spy, add_document, sql) -> None:
    add_document(tenants.alice, tenants.org_a, allow=True)
    sql("UPDATE documents SET index_version = 'other/model|v1'")
    assert _ask(tenants.alice, tenants.org_a).json()[1]["content"] == NOT_SUPPORTED_ANSWER
    assert spy.requests == []


def test_no_context_means_no_chats() -> None:
    with get_sessionmaker()() as db:
        for table in ("conversations", "messages", "usage_logs"):
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
