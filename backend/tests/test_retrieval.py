"""Keyword search, the merge of two rankings, and the rules that each search must follow alone."""

from functools import partial
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_sessionmaker, tenant_session
from app.models import Role
from app.security.dependencies import OrgContext
from app.services import retrieval
from app.services.ingestion import index_version
from app.services.retrieval import (
    RetrievedChunk,
    keyword_search,
    merge_rankings,
    search,
    vector_search,
)
from tests.fakes import WordEmbedder

# --- Merging two rankings: no database ------------------------------------------------------------


def _ranking(kind: str, *names: str) -> list[RetrievedChunk]:
    """Chunks with readable names instead of IDs. Earlier letters have a higher similarity."""
    return [
        RetrievedChunk(name, uuid4(), None, name, False, 1 - ord(name) / 1000, **{kind: rank})
        for rank, name in enumerate(names, 1)
    ]


def _merge(by_meaning: str, by_words: str, k: int = 60) -> str:
    merged = merge_rankings(
        _ranking("vector_rank", *by_meaning), _ranking("keyword_rank", *by_words), k
    )
    return "".join(chunk.content for chunk in merged)


def test_chunk_in_both_lists_beats_the_first_of_one_list() -> None:
    # k = 60:  C = 1/63 + 1/63 = 0.0317,  A = D = 1/61 = 0.0164
    assert _merge("ABC", "DEC") == "CADBE"


def test_small_k_favours_the_first_places() -> None:
    # k = 1:  A = 1/2 = 0.5,  C = 1/5 + 1/5 = 0.4.   k = 60:  C = 2/64, A = 1/61
    assert _merge("ABXC", "DEYC", k=1)[0] == "A"
    assert _merge("ABXC", "DEYC", k=60)[0] == "C"


def test_merge_keeps_both_ranks_and_every_chunk_once() -> None:
    merged = merge_rankings(_ranking("vector_rank", "A", "B"), _ranking("keyword_rank", "B"), 60)
    assert [(c.content, c.vector_rank, c.keyword_rank) for c in merged] == [
        ("B", 2, 1),
        ("A", 1, None),
    ]


def test_merge_with_an_empty_list_keeps_the_order() -> None:
    assert _merge("BAC", "") == "BAC"
    assert _merge("", "CBA") == "CBA"
    assert _merge("", "") == ""


# --- With the database ----------------------------------------------------------------------------


@pytest.fixture
def add(owner_engine):
    """Store a processed document with one chunk."""

    def add_document(org: str, content: str, *, allow=False, status="ready", version=None) -> None:
        with owner_engine.begin() as conn:
            document = uuid4()
            conn.execute(
                text(
                    "INSERT INTO documents (id, organization_id, storage_key, filename, "
                    "mime_type, size_bytes, checksum, status, index_version, external_ai_allowed) "
                    "VALUES (:id, :org, :key, 'f', 'm', 1, :key, :status, :version, :allow)"
                ),
                {
                    "id": document,
                    "org": org,
                    "key": str(document),
                    "status": status,
                    "version": version or index_version(),
                    "allow": allow,
                },
            )
            conn.execute(
                text(
                    "INSERT INTO document_chunks (id, organization_id, document_id, chunk_index, "
                    "content, embedding) VALUES (gen_random_uuid(), :org, :doc, 0, :content, :v)"
                ),
                {"org": org, "doc": document, "content": content, "v": str(_embed(content))},
            )

    return add_document


def _embed(content: str) -> list[float]:
    return next(WordEmbedder().embed([content]))


def _context(org: str) -> OrgContext:
    return OrgContext(UUID(org), uuid4(), Role.MEMBER)


def _run(find: str, db: Session, org: str, question: str, *, for_external_ai=False) -> list[str]:
    """Run ONE of the two searches, without the later merge and similarity limit."""
    run = {
        "vector": partial(vector_search, db, _context(org), _embed(question)),
        "keyword": partial(keyword_search, db, _context(org), question, _embed(question)),
    }[find]
    return [chunk.content for chunk in run(for_external_ai=for_external_ai, limit=100)]


each_search = pytest.mark.parametrize("find", ["vector", "keyword"])


@pytest.mark.integration
@each_search
def test_each_search_filters_by_organization_itself(tenants, add, owner_engine, find) -> None:
    """The owner connection sees every tenant's rows, so only the query's own filter can help."""
    add(tenants.org_a, "Salary list of Org A")
    add(tenants.org_b, "Salary list of Org B")
    with Session(owner_engine) as db:
        assert db.execute(text("SELECT count(*) FROM document_chunks")).scalar_one() == 2
        assert _run(find, db, tenants.org_a, "salary list") == ["Salary list of Org A"]
        assert _run(find, db, tenants.org_b, "salary list") == ["Salary list of Org B"]
        assert _run(find, db, str(uuid4()), "salary list") == []


@pytest.mark.integration
@each_search
def test_database_blocks_each_search_even_if_the_filter_is_wrong(tenants, add, find) -> None:
    """The opposite test: the query asks for Org A, but the connection belongs to Org B."""
    add(tenants.org_a, "Salary list of Org A")
    with tenant_session(UUID(tenants.org_b)) as db:
        assert _run(find, db, tenants.org_a, "salary list") == []
    with get_sessionmaker()() as db:  # nobody's connection
        assert _run(find, db, tenants.org_a, "salary list") == []
    with tenant_session(UUID(tenants.org_a)) as db:
        assert _run(find, db, tenants.org_a, "salary list") == ["Salary list of Org A"]


@pytest.mark.integration
@each_search
def test_one_connection_never_mixes_tenants(tenants, add, find) -> None:
    """Connections are reused. The tenant must change with every session, for each search."""
    add(tenants.org_a, "Salary list of Org A")
    add(tenants.org_b, "Salary list of Org B")
    used = set()
    for org, name in [(tenants.org_a, "A"), (tenants.org_b, "B")] * 3:
        with tenant_session(UUID(org)) as db:
            used.add(db.execute(text("SELECT pg_backend_pid()")).scalar_one())
            assert _run(find, db, org, "salary list") == [f"Salary list of Org {name}"]
            db.commit()  # ends the transaction; the next one must get the same tenant again
            assert _run(find, db, org, "salary list") == [f"Salary list of Org {name}"]
    assert len(used) < 6  # at least one connection really was reused


@pytest.mark.integration
@each_search
def test_each_search_respects_consent_itself(tenants, add, find) -> None:
    add(tenants.org_a, "Salary list, private")
    add(tenants.org_a, "Salary list, allowed", allow=True)
    with tenant_session(UUID(tenants.org_a)) as db:
        external = _run(find, db, tenants.org_a, "salary list", for_external_ai=True)
        local = _run(find, db, tenants.org_a, "salary list")
    assert external == ["Salary list, allowed"]
    assert len(local) == 2


@pytest.mark.integration
@each_search
def test_each_search_uses_only_finished_documents(tenants, add, find) -> None:
    add(tenants.org_a, "Salary list, processing", status="processing")
    add(tenants.org_a, "Salary list, other model", version="other/model|v1")
    with tenant_session(UUID(tenants.org_a)) as db:
        assert _run(find, db, tenants.org_a, "salary list") == []


@pytest.fixture
def keywords(tenants, add):
    """Search Org A's chunks by words only."""

    def find(question: str, *contents: str) -> list[str]:
        for content in contents:
            add(tenants.org_a, content)
        with tenant_session(UUID(tenants.org_a)) as db:
            return _run("keyword", db, tenants.org_a, question)

    return find


@pytest.mark.integration
def test_keywords_find_codes_and_other_forms_of_a_word(keywords) -> None:
    first, second = "E-207 means no connection", "E-118 means low battery. Order 207 was sent"
    assert keywords("E-207?", first, second) == [first]  # not "E" and "207" in different places
    assert keywords("connections") == [first]
    assert keywords("BATTERIES") == [second]


@pytest.mark.integration
def test_one_shared_word_is_enough_and_more_rank_higher(keywords) -> None:
    one, two = "Parking is free", "Parking costs money on Monday"
    assert keywords("Is parking on Monday forbidden?", one, two) == [two, one]
    assert keywords("Elephants") == []


@pytest.mark.integration
@pytest.mark.parametrize(
    "question",
    [
        "the of and",  # only words that are left out of the index
        "?!",
        " ",
        "",
        "'",
        "\\",
        "a' | 'b",
        "!parking",
        "-parking",
        '"parking',
        "& | ! <-> ( ) :*",
        "'); DROP TABLE document_chunks; --",
        "пароль 密码 🔑",
        "x" * 5000,
    ],
)
def test_no_input_breaks_keyword_search(keywords, question) -> None:
    # "!parking" and "-parking" must look for "parking", not for every chunk without it.
    expected = ["Parking is free"] if "parking" in question else []
    assert keywords(question, "Parking is free", "Unrelated text") == expected


@pytest.mark.integration
def test_words_follow_the_text(tenants, add, keywords, owner_engine) -> None:
    assert keywords("parking", "Parking is free") == ["Parking is free"]
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE document_chunks SET content = 'Lunch is free'"))
    assert keywords("parking") == []
    assert keywords("lunch") == ["Lunch is free"]


# --- The modes ------------------------------------------------------------------------------------


@pytest.fixture
def in_mode(tenants, monkeypatch):
    def find(mode: str, question: str, **settings) -> list[RetrievedChunk]:
        for name, value in {"mode": mode, **settings}.items():
            monkeypatch.setattr(get_settings(), f"retrieval_{name}", value)
        with tenant_session(UUID(tenants.org_a)) as db:
            return search(
                db, _context(tenants.org_a), question, _embed(question), for_external_ai=False
            )

    return find


def test_vector_is_the_default() -> None:
    fields = type(get_settings()).model_fields
    assert fields["retrieval_mode"].default == "vector"


@pytest.mark.integration
def test_vector_mode_never_runs_the_keyword_search(tenants, add, in_mode, monkeypatch) -> None:
    add(tenants.org_a, "Parking is free")

    def fail(*_args, **_kwargs):
        raise AssertionError("keyword search was used")

    monkeypatch.setattr(retrieval, "keyword_search", fail)
    (found,) = in_mode("vector", "Parking is free")
    assert (found.vector_rank, found.keyword_rank) == (1, None)
    with pytest.raises(AssertionError, match="keyword search was used"):
        in_mode("hybrid", "Parking is free")


@pytest.mark.integration
def test_every_mode_keeps_the_limits(tenants, add, in_mode) -> None:
    for number in range(8):
        add(tenants.org_a, f"Parking is free on level {number}")
    # Hardly similar, but first for the keyword search, because it repeats the words.
    add(tenants.org_a, "Parking free " * 9 + " ".join(f"word{n}" for n in range(40)))
    for mode in ("vector", "keyword", "hybrid"):
        found = in_mode(mode, "Parking is free", top_k=6, min_similarity=0.5)
        assert len(found) == 6  # what is left out for being unrelated makes room for another
        assert all(chunk.similarity >= 0.5 for chunk in found)
        # With room for all, only the one that is hardly similar is left out.
        assert len(in_mode(mode, "Parking is free", top_k=20)) == 8
        assert len(in_mode(mode, "Parking is free", top_k=20, min_similarity=-1)) == 9


@pytest.mark.integration
def test_unrelated_question_finds_nothing_in_every_mode(tenants, add, in_mode) -> None:
    add(tenants.org_a, "Parking is free on every level of the building at night")
    for mode in ("vector", "keyword", "hybrid"):
        assert in_mode(mode, "Who built the pyramids of Giza and when") == []
