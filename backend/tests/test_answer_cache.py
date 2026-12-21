"""Reusing answers: when it may happen, and above all when it must not."""

import json
import time
from uuid import UUID, uuid4

import pytest
import redis
from sqlalchemy import text

from app.core.config import get_settings
from app.llm import get_llm
from app.models import CacheResult
from app.services import documents, ingestion
from app.services.answer_cache import (
    AnswerCache,
    SavedAnswer,
    answer_version,
    compatible,
    decisive_parts,
    get_answer_cache,
    normalize,
)
from app.services.embeddings import get_embedder
from app.services.storage import DocumentStorage
from tests.fakes import SpyLLM, WordEmbedder

LEAVE = "Employees get twenty days of paid leave every year"
QUESTION = "How many days of paid leave do employees get every year?"
SAME_WORDS = "Every year, how many days of paid leave do employees get?"

# --- Comparing questions --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "other",
    ["who founded acme?", "  Who   founded\nAcme ", "WHO FOUNDED ACME?!", "Who founded Acme."],
)
def test_the_same_question(other) -> None:
    assert normalize(other) == normalize("Who founded Acme?")


@pytest.mark.parametrize(
    "other", ["Who found Acme?", "Who founded Acme-2?", "Who founded .Acme?", "Who founded Ácme?"]
)
def test_not_the_same_question(other) -> None:
    assert normalize(other) != normalize("Who founded Acme?")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Who can approve it?", "Who cannot approve it?"),
        ("Who can approve it?", "Who can't approve it?"),
        ("Is it included?", "Isn\u2019t it included?"),
        ("Revenue in 2025?", "Revenue in 2024?"),
        ("Growth from 2024 to 2025?", "Growth from 2025 to 2024?"),
        ("What does E-207 mean?", "What does E-208 mean?"),
        ("What costs $1.5 million?", "What costs $15 million?"),
        ("Rules for two employees?", "Rules for three employees?"),
        ("The highest salary?", "The lowest salary?"),
        ("Leave before the trial period?", "Leave after the trial period?"),
        ("Is paid leave possible?", "Is unpaid leave possible?"),
        ("Who approved the budget?", "When was the budget approved?"),
        ("What does error E-207 mean?", "What causes error E-207?"),
        ("Who approves expenses?", "Who approves travel expenses?"),
        ("What is the return policy?", "What is the return policy in France?"),
        ("How long is the data stored?", "Where is the data stored?"),
    ],
)
def test_decisive_differences(one, other) -> None:
    assert not compatible(decisive_parts(one), decisive_parts(other))
    assert not compatible(decisive_parts(other), decisive_parts(one))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("How many employees does Acme Corp have?", "Acme Corp has how many employees?"),
        ("Who can't join?", "Who cannot join?"),
        ("When does the warranty end?", "The warranty ends when?"),
        ("The maximum price?", "How much may it cost at most?"),
        ("Whose approval is needed?", "Who can approve it?"),
        ("What does it cost?", "How much does it cost?"),
        ("What causes error E-207?", "Why does error E-207 appear?"),
        ("What are the steps to install an update?", "How do I install updates?"),
        ("What is the leave policy?", "leave policy"),
        ("What is the battery life?", "How long does the battery last?"),
        ("Is training paid for by the company?", "Does the company pay for training?"),
    ],
)
def test_other_differences_are_left_to_the_similarity(one, other) -> None:
    assert compatible(decisive_parts(one), decisive_parts(other))


def test_version_depends_on_everything_that_changes_answers() -> None:
    settings = get_settings()
    versions = {
        answer_version("docs", "gemini", "lite", settings),
        answer_version("other docs", "gemini", "lite", settings),
        answer_version("docs", "groq", "lite", settings),
        answer_version("docs", "gemini", "large", settings),
    }
    for change in (
        {"llm_thinking_level": "high"},
        {"groq_reasoning_effort": "high"},
        {"embedding_model": "other"},
        {"retrieval_mode": "hybrid"},
        {"retrieval_top_k": 3},
        {"retrieval_candidates": 30},
        {"retrieval_rrf_k": 10},
        {"retrieval_min_similarity": 0.6},
    ):
        versions.add(answer_version("docs", "gemini", "lite", settings.model_copy(update=change)))
    assert len(versions) == 12


# --- The cache by itself --------------------------------------------------------------------------


@pytest.fixture
def client():
    settings = get_settings()
    assert settings.redis_url.endswith("/3"), "refusing to use a non-test Redis database"
    with redis.Redis.from_url(settings.redis_url, decode_responses=True) as client:
        client.flushdb()
        yield client
        client.flushdb()


@pytest.fixture
def semantic(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "answer_cache", "semantic")


@pytest.fixture
def exact(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "answer_cache", "exact")


ORG = uuid4()
CITATION = {
    "number": 1,
    "chunk_id": str(uuid4()),
    "document_id": str(uuid4()),
    "page_number": None,
}
ANSWER = SavedAnswer("Twenty days [1].", [CITATION])


def _embed(question: str) -> list[float]:
    return next(WordEmbedder().embed([question]))


def _save(cache: AnswerCache, question: str = QUESTION, *, org=ORG, version="v1") -> None:
    cache.save(org, version, question, _embed(question), ANSWER)


def _find(cache: AnswerCache, question: str = QUESTION, *, org=ORG, version="v1"):
    return cache.find(org, version, question, lambda: _embed(question))


@pytest.mark.integration
@pytest.mark.usefixtures("semantic")
class TestCache:
    def test_exact_and_semantic(self, client) -> None:
        cache = AnswerCache(client)
        assert _find(cache).result == CacheResult.MISS
        _save(cache)
        assert _find(cache, QUESTION.upper()).result == CacheResult.EXACT
        reworded = _find(cache, SAME_WORDS)
        assert (reworded.result, reworded.answer) == (CacheResult.SEMANTIC, ANSWER)
        assert reworded.similarity == pytest.approx(1)

    def test_too_different(self, client) -> None:
        cache = AnswerCache(client)
        _save(cache)
        other = _find(cache, "How many days of paid leave do managers get every year?")
        assert (other.result, other.answer) == (CacheResult.MISS, None)
        assert 0.8 < other.similarity < 0.95  # logged, to choose the limit later

    def test_similar_vector_but_decisive_word(self, client) -> None:
        cache = AnswerCache(client)
        cache.save(ORG, "v1", "Who can approve it?", [1.0] * 384, ANSWER)
        found = cache.find(ORG, "v1", "Who cannot approve it?", lambda: [1.0] * 384)
        assert (found.result, found.similarity) == (CacheResult.MISS, None)

    @pytest.mark.parametrize(
        "question", ["छुट्टी के कितने दिन?", "¿Cuántos días?", "How many days? " * 25]
    )
    def test_only_short_english_text_is_compared_by_meaning(self, client, question) -> None:
        cache = AnswerCache(client)
        cache.save(ORG, "v1", question, [1.0] * 384, ANSWER)
        other = cache.find(ORG, "v1", question + " x", lambda: [1.0] * 384)
        assert other.result == CacheResult.MISS
        assert cache.find(ORG, "v1", question, list).result == CacheResult.EXACT

    def test_other_organization_and_other_version(self, client) -> None:
        cache = AnswerCache(client)
        _save(cache)
        for question in (QUESTION, SAME_WORDS):
            assert _find(cache, question, org=uuid4()).answer is None
            assert _find(cache, question, version="v2").answer is None

    def test_entry_in_the_wrong_place(self, client) -> None:
        """Even if a mistake copied one organization's entries to another, they are not used."""
        cache, other = AnswerCache(client), uuid4()
        _save(cache)
        for kind in ("questions", "texts"):
            client.copy(f"answers:{ORG}:{kind}", f"answers:{other}:{kind}")
        for question in (QUESTION, SAME_WORDS):
            assert _find(cache, question, org=other).answer is None

    def test_outdated_entry_does_not_hide_a_usable_one(self, client) -> None:
        cache = AnswerCache(client)
        _save(cache, SAME_WORDS, version="v1")
        cache.save(ORG, "v2", "Paid leave?", [1.0, 0.1] + [0.0] * 382, ANSWER)
        found = cache.find(ORG, "v2", "Paid leave, please?", lambda: [1.0] + [0.0] * 383)
        assert found.result == CacheResult.SEMANTIC
        cache.save(ORG, "v1", "Paid leave now?", [1.0] + [0.0] * 383, ANSWER)
        found = cache.find(ORG, "v2", "Paid leave, please?", lambda: [1.0] + [0.0] * 383)
        assert (found.result, found.similarity < 1) == (CacheResult.SEMANTIC, True)

    def test_outdated_text_is_rejected_by_itself(self, client) -> None:
        cache, key = AnswerCache(client), f"answers:{ORG}:texts"
        _save(cache)
        ((field, value),) = client.hgetall(key).items()
        client.hset(key, field, json.dumps(json.loads(value) | {"version": "v0"}))
        for question in (QUESTION, SAME_WORDS):
            assert _find(cache, question).answer is None

    def test_expiry(self, client, monkeypatch) -> None:
        cache, now = AnswerCache(client), time.time()
        _save(cache)
        for kind in ("questions", "texts"):
            assert 0 < client.ttl(f"answers:{ORG}:{kind}") <= 24 * 3600
        monkeypatch.setattr(time, "time", lambda: now + 24 * 3600 + 5)
        # A newer answer keeps the key alive. The old answer must not live on with it.
        cache.save(ORG, "v1", "Something else?", _embed("Something else?"), ANSWER)
        assert _find(cache).answer is None
        assert _find(cache, SAME_WORDS).answer is None

    def test_oldest_entries_make_room(self, client, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "answer_cache_max_entries", 3)
        cache = AnswerCache(client)
        names = ["apple", "banana", "cherry", "date", "elderberry"]
        for name in names:
            _save(cache, name)
        assert [_find(cache, name).answer is not None for name in names] == [
            False, False, True, True, True,
        ]  # fmt: skip
        assert client.hlen(f"answers:{ORG}:questions") == client.hlen(f"answers:{ORG}:texts") == 3

    def test_clear_removes_one_organization_only(self, client) -> None:
        cache, other = AnswerCache(client), uuid4()
        _save(cache)
        _save(cache, org=other)
        cache.clear(ORG)
        assert client.keys(f"answers:{ORG}*") == []
        assert _find(cache, org=other).answer == ANSWER

    @pytest.mark.parametrize(
        "damaged", ["", "x", "[]", "null", "{}", '{"version": "v1"}', "nested", "no citation"]
    )
    def test_damaged_entries_are_ignored(self, client, damaged) -> None:
        cache = AnswerCache(client)
        _save(cache)
        for kind in ("questions", "texts"):
            key = f"answers:{ORG}:{kind}"
            ((field, value),) = client.hgetall(key).items()
            changes = {
                "nested": {"citations": [{"chunk_id": 5}], "vector": "AAAA"},
                "no citation": {"citations": [], "vector": "%"},
            }.get(damaged)
            client.hset(key, field, json.dumps(json.loads(value) | changes) if changes else damaged)
        for question in (QUESTION, SAME_WORDS):
            assert _find(cache, question).result == CacheResult.MISS

    def test_questions_are_not_stored_as_text(self, client) -> None:
        _save(AnswerCache(client))
        stored = "".join(
            field + value
            for key in client.keys("answers:*")
            for field, value in client.hgetall(key).items()
        )
        assert "paid leave" not in stored.lower()


# --- Through the API ------------------------------------------------------------------------------


@pytest.fixture
def sql(owner_engine):
    def run(statement: str):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement))
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def spy(new_user):
    """One model for everybody. `new_user` creates the app that all test users share."""
    spy = SpyLLM()
    app = new_user("app").http.app
    app.dependency_overrides.update({get_llm: lambda: spy, get_embedder: WordEmbedder})
    yield spy
    app.dependency_overrides.clear()


@pytest.fixture
def add_document(monkeypatch, bucket):
    def add(user, org: str, content: str = LEAVE, *, allow: bool = True) -> str:
        sent = []
        monkeypatch.setattr(ingestion, "send_job", lambda *message: sent.append(message))
        url = f"/api/v1/organizations/{org}/documents"
        response = user.http.post(url, files={"file": ("policy.txt", content.encode())})
        assert response.status_code == 201, response.text
        ingestion.process_job(*sent[0], DocumentStorage(get_settings()), WordEmbedder)
        document = f"{url}/{response.json()['id']}"
        if allow:
            _allow(user, document, True)
        return document

    return add


def _allow(user, document: str, allowed: bool) -> None:
    response = user.http.put(f"{document}/external-ai", json={"allowed": allowed})
    assert response.status_code == 200


def _ask(user, org: str, question: str = QUESTION):
    chats = f"/api/v1/organizations/{org}/conversations"
    chat = user.http.post(chats, json={"title": "Leave"}).json()["id"]
    return user.http.post(f"{chats}/{chat}/messages", json={"question": question})


def _results(sql) -> list[str | None]:
    return [r["cache_result"] for r in sql("SELECT * FROM usage_logs ORDER BY created_at")]


@pytest.mark.integration
def test_members_share_answers(new_user, spy, add_document, semantic, sql) -> None:
    owner, member = new_user("owner"), new_user("member")
    org = owner.create_org("Acme")
    owner.add_member(org, member.email)
    add_document(owner, org)

    first = _ask(owner, org).json()
    same = _ask(member, org, QUESTION.lower()).json()
    reworded = _ask(member, org, SAME_WORDS).json()

    assert len(spy.requests) == 1
    assert [m["content"] for m in reworded] == [SAME_WORDS, "Twenty days [1]."]
    for reply in (same, reworded):
        assert reply[1]["citations"] == first[1]["citations"]
    assert first[1]["citations"][0]["snippet"] == LEAVE
    logs = sql("SELECT * FROM usage_logs ORDER BY created_at")
    assert [log["cache_result"] for log in logs] == ["miss", "exact", "semantic"]
    assert [log["prompt_tokens"] for log in logs] == [1000, None, None]  # nothing was sent
    assert [log["outcome"] for log in logs] == ["answered"] * 3
    assert logs[2]["cache_similarity"] == pytest.approx(1)


@pytest.mark.integration
def test_each_organization_has_its_own_answers(tenants, spy, add_document, semantic, sql) -> None:
    """Both have the same file, ask the same question, and still never share an answer."""
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.bob, tenants.org_b)
    spy.answer = "Twenty days, ORG-A-SECRET [1]."
    _ask(tenants.alice, tenants.org_a)
    spy.answer = "Twenty days [1]."
    for question in (QUESTION, SAME_WORDS):
        answer = _ask(tenants.bob, tenants.org_b, question).json()[1]
        assert "ORG-A-SECRET" not in answer["content"]
    assert len(spy.requests) == 2
    assert _results(sql) == ["miss", "miss", "semantic"]
    chats = f"/api/v1/organizations/{tenants.org_a}/conversations"
    assert tenants.bob.http.get(chats).status_code == 404


@pytest.mark.integration
def test_one_person_in_two_organizations(tenants, spy, add_document, semantic) -> None:
    tenants.bob.add_member(tenants.org_b, tenants.alice.email)
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.bob, tenants.org_b, LEAVE + ".")
    _ask(tenants.alice, tenants.org_a)
    _ask(tenants.alice, tenants.org_b)
    assert len(spy.requests) == 2


@pytest.mark.integration
def test_citations_of_another_tenant_are_rejected(
    tenants, spy, add_document, semantic, client
) -> None:
    """The last lock: a forged entry that passes every check in Redis fails in PostgreSQL."""
    add_document(tenants.alice, tenants.org_a)
    add_document(tenants.bob, tenants.org_b)
    foreign = _ask(tenants.alice, tenants.org_a) and next(
        json.loads(v)["citations"]
        for v in client.hgetall(f"answers:{UUID(tenants.org_a)}:texts").values()
    )
    _ask(tenants.bob, tenants.org_b)
    key = f"answers:{UUID(tenants.org_b)}:texts"
    ((field, value),) = client.hgetall(key).items()
    forged = json.loads(value) | {"text": "ORG-A-SECRET [1].", "citations": foreign}
    client.hset(key, field, json.dumps(forged))
    assert _ask(tenants.bob, tenants.org_b).json()[1]["content"] == "Twenty days [1]."
    assert len(spy.requests) == 3


@pytest.mark.integration
@pytest.mark.parametrize("change", ["upload", "delete", "forbid", "allow another", "reprocess"])
def test_no_reuse_after_a_change(
    tenants, spy, add_document, semantic, monkeypatch, sql, change
) -> None:
    user, org = tenants.alice, tenants.org_a
    document = add_document(user, org)
    other = add_document(user, org, "Paid leave of employees: ask your manager", allow=False)
    _ask(user, org)
    _ask(user, org)
    assert len(spy.requests) == 1

    # The version alone must be enough, even if clearing Redis fails.
    monkeypatch.setattr(AnswerCache, "clear", lambda *_: None)
    if change == "upload":
        add_document(user, org, "Paid leave for employees every year is thirty days")
    elif change == "delete":
        assert user.http.delete(document).status_code == 204
    elif change == "forbid":
        _allow(user, document, False)
    elif change == "allow another":
        _allow(user, other, True)
    else:
        sql("UPDATE documents SET index_version = index_version || '-new'")
    for question in (QUESTION, SAME_WORDS):
        answer = _ask(user, org, question).json()[1]["content"]
        if change in ("delete", "forbid"):
            assert "Twenty days" not in answer
    # The next question is never answered from before the change.
    assert _results(sql)[:3] == ["miss", "exact", "miss"]


@pytest.mark.integration
def test_consent_given_again(tenants, spy, add_document, semantic) -> None:
    document = add_document(tenants.alice, tenants.org_a)
    _ask(tenants.alice, tenants.org_a)
    _allow(tenants.alice, document, False)
    assert "Twenty days" not in _ask(tenants.alice, tenants.org_a).json()[1]["content"]
    _allow(tenants.alice, document, True)
    _ask(tenants.alice, tenants.org_a)
    assert len(spy.requests) == 2


@pytest.mark.integration
@pytest.mark.parametrize("change", ["delete", "forbid"])
def test_saved_text_is_removed_at_once(
    tenants, spy, add_document, semantic, client, change
) -> None:
    document = add_document(tenants.alice, tenants.org_a)
    _ask(tenants.alice, tenants.org_a)
    assert len(client.keys(f"answers:{tenants.org_a}:*")) == 2
    if change == "delete":
        assert tenants.alice.http.delete(document).status_code == 204
    else:
        _allow(tenants.alice, document, False)
    assert client.keys(f"answers:{tenants.org_a}:*") == []


@pytest.mark.integration
def test_document_changed_while_the_model_answers(
    tenants, spy, add_document, semantic, client, monkeypatch
) -> None:
    document = add_document(tenants.alice, tenants.org_a)
    generate = spy.generate

    def forbid_while_answering(request):
        _allow(tenants.alice, document, False)
        return generate(request)

    monkeypatch.setattr(spy, "generate", forbid_while_answering)
    assert _ask(tenants.alice, tenants.org_a).status_code == 201
    assert client.keys("answers:*") == []


@pytest.mark.integration
@pytest.mark.parametrize("answer", ["NOT_FOUND", "Twenty days.", "Twenty days [9].", None])
def test_only_verified_answers_are_kept(
    tenants, spy, add_document, semantic, client, answer
) -> None:
    add_document(tenants.alice, tenants.org_a)
    if answer is None:
        spy.error = "model_timeout"
    else:
        spy.answer = answer
    _ask(tenants.alice, tenants.org_a)
    _ask(tenants.alice, tenants.org_a)
    assert len(spy.requests) == 2
    assert client.keys("answers:*") == []


@pytest.mark.integration
def test_modes(tenants, spy, add_document, exact, monkeypatch, client, sql) -> None:
    add_document(tenants.alice, tenants.org_a)
    for question in (QUESTION, QUESTION, SAME_WORDS):
        _ask(tenants.alice, tenants.org_a, question)
    monkeypatch.setattr(get_settings(), "answer_cache", "off")
    _ask(tenants.alice, tenants.org_a)
    assert len(spy.requests) == 3
    assert _results(sql) == ["miss", "exact", "miss", None]


@pytest.mark.integration
def test_redis_is_down(tenants, spy, add_document, semantic, monkeypatch, sql, caplog) -> None:
    """Questions, consent changes and deletions work as without a cache, and without long waits."""
    broken = AnswerCache(redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.25))
    app = tenants.alice.http.app
    monkeypatch.setitem(app.dependency_overrides, get_answer_cache, lambda: broken)
    monkeypatch.setattr(documents, "get_answer_cache", lambda: broken)
    document = add_document(tenants.alice, tenants.org_a)
    for _ in range(2):
        assert _ask(tenants.alice, tenants.org_a).json()[1]["content"] == "Twenty days [1]."
    assert _results(sql) == ["error", "error"]
    assert "Twenty days" not in caplog.text
    _allow(tenants.alice, document, False)
    assert tenants.alice.http.delete(document).status_code == 204
