"""Workflows from the start to the result, with the real database and invented models."""

import json
import logging
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import get_settings
from app.db.session import get_sessionmaker, tenant_session
from app.llm import LLMError, LLMResponse, get_llm
from app.llm.fake import TEST_MODE_WORKFLOW, FakeProvider
from app.models import WorkflowRun, WorkflowStep
from app.services import ingestion
from app.services.storage import DocumentStorage
from app.workflows import runs
from app.workflows.errors import MESSAGES, WorkflowError
from app.workflows.limits import LIMITS
from app.workflows.tools import TOOLS, call_tool
from tests.fakes import WordEmbedder

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]

LEAVE = "Employees get twenty days of paid leave every year"


class ScriptedLLM:
    """An external model that gives these answers one after the other, and repeats the last one.

    `on_request` lets a test act while the model is "working". An answer can also be an error.
    """

    name = "scripted"
    model = "scripted-1"
    is_external = True

    def __init__(self, *answers, on_request=lambda number: None) -> None:
        self.answers = answers or ("A policy about leave [1].",)
        self.on_request = on_request
        self.requests = []

    def generate(self, request) -> LLMResponse:
        self.requests.append(request)
        self.on_request(len(self.requests))
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return LLMResponse(answer, input_tokens=1000, output_tokens=100)

    @property
    def everything_sent(self) -> str:
        return "".join(request.system + request.user for request in self.requests)


@pytest.fixture
def sql(owner_engine):
    """Run SQL as the owner, who sees all tenants."""

    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def sent(monkeypatch) -> list[tuple[UUID, UUID, UUID]]:
    """Queue messages sent so far, as (organization, user, run)."""
    messages: list[tuple[UUID, UUID, UUID]] = []
    monkeypatch.setattr(runs, "send_run", lambda *message: messages.append(message))
    return messages


@pytest.fixture
def use_llm(tenants):
    """The model that the API and the worker have been set up with. The fake one by default."""
    overrides = tenants.alice.http.app.dependency_overrides

    def use(llm):
        overrides[get_llm] = lambda: llm
        return llm

    yield use
    overrides.clear()


@pytest.fixture
def work(sent, tenants):
    """Let a worker process the newest message."""

    def do(*, limits=LIMITS, message=None) -> None:
        llm = tenants.alice.http.app.dependency_overrides.get(get_llm, FakeProvider)()
        runs.execute_run(
            *(message or sent[-1]),
            llm=llm,
            settings=get_settings(),
            load_embedder=WordEmbedder,
            limits=limits,
        )

    return do


def _org(org: str) -> str:
    return f"/api/v1/organizations/{org}"


@pytest.fixture
def add_document(monkeypatch):
    """Upload and process a document; returns its ID."""

    def add(user, org: str, content: str = LEAVE, *, name="policy.txt", allow=True) -> str:
        jobs = []
        monkeypatch.setattr(ingestion, "send_job", lambda *message: jobs.append(message))
        response = user.http.post(
            f"{_org(org)}/documents", files={"file": (name, content.encode())}
        )
        assert response.status_code == 201, response.text
        ingestion.process_job(*jobs[0], DocumentStorage(get_settings()), WordEmbedder)
        document_id = response.json()["id"]
        if allow:
            assert _consent(user, org, document_id, True).status_code == 200
        return document_id

    return add


def _consent(user, org: str, document_id: str, allowed: bool):
    url = f"{_org(org)}/documents/{document_id}/external-ai"
    return user.http.put(url, json={"allowed": allowed})


def _summarize(user, org: str, document_id: str):
    return user.http.post(
        f"{_org(org)}/workflows/summarize/runs", json={"document_id": document_id}
    )


def _compare(user, org: str, *document_ids: str, **more):
    body = {"document_ids": list(document_ids), **more}
    return user.http.post(f"{_org(org)}/workflows/compare/runs", json=body)


def _report(user, org: str, topic: str = "paid leave"):
    return user.http.post(f"{_org(org)}/workflows/report/runs", json={"topic": topic})


def _url(org: str, response) -> str:
    """Where to read the run that was just started."""
    assert response.status_code == 201, response.text
    return f"{_org(org)}/workflow-runs/{response.json()['id']}"


def _started(user, org: str, document_id: str) -> str:
    return _url(org, _summarize(user, org, document_id))


def _read(user, url: str) -> dict:
    response = user.http.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def _paragraphs(count: int, rule: str = "Rule") -> str:
    """A document with exactly this many passages."""
    return "\n\n".join(f"{rule} {n}: " + f"word{n} " * 110 for n in range(1, count + 1))


# --- Summarize ------------------------------------------------------------------------------------


def test_summary_of_a_whole_document(tenants, sent, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(12), name="Alice Miller rules.txt")
    model = use_llm(ScriptedLLM("Twelve rules [1].\n- The last one matters most [12]."))

    response = _summarize(alice, org, document)
    assert response.status_code == 201
    started = response.json()
    assert started["type"] == "summarize"
    assert started["status"] == "queued"
    assert started["documents"] == [{"id": document, "filename": "Alice Miller rules.txt"}]
    assert started["steps"] == started["sections"] == []
    assert sent == [(UUID(org), alice.id, UUID(started["id"]))]

    work()
    done = _read(alice, f"{_org(org)}/workflow-runs/{started['id']}")
    assert done["status"] == "succeeded"
    assert done["sections"] == [
        {"heading": None, "text": "Twelve rules [1].\n- The last one matters most [12]."}
    ]
    assert [c["number"] for c in done["citations"]] == [1, 12]
    assert done["citations"][1]["snippet"].startswith("Rule 12:")
    assert done["citations"][1]["filename"] == "Alice Miller rules.txt"
    assert done["notes"] == []
    assert done["error"] is None
    assert done["started_at"] < done["completed_at"]

    read, write = done["steps"]
    assert (read["position"], read["action"], read["passages"]) == (1, "read", 12)
    assert read["tool"] == write["tool"] == "summarize_document"
    assert read["document"]["id"] == document
    assert read["provider"] is None
    assert (write["position"], write["action"], write["status"]) == (2, "write", "succeeded")
    assert (write["provider"], write["model"]) == ("scripted", "scripted-1")
    assert (write["prompt_tokens"], write["completion_tokens"]) == (1000, 100)
    assert write["duration_ms"] >= 0

    # The model saw every passage once, in order, but no name of a file or a person.
    (request,) = model.requests
    (shown,) = json.loads(request.user)["documents"]
    assert [s["number"] for s in shown["sources"]] == list(range(1, 13))
    assert [s["text"].split(":")[0] for s in shown["sources"]] == [
        f"Rule {n}" for n in range(1, 13)
    ]
    for private in ("Alice", "example.com", "Org A", document, org):
        assert private not in model.everything_sent


def test_long_document_is_read_in_parts(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(9))
    model = use_llm(
        ScriptedLLM(
            "- The first rules [1][3].", "NOT_FOUND", "- The last rule [9].", "Rules [1]. End [9]."
        )
    )
    url = _started(alice, org, document)
    work(limits=replace(LIMITS, part_characters=2100))

    done = _read(alice, url)
    assert done["status"] == "succeeded"
    assert [(s["action"], s["part"], s["parts"]) for s in done["steps"]] == [
        ("read", None, None),
        ("take_notes", 1, 3),
        ("take_notes", 2, 3),
        ("take_notes", 3, 3),
        ("write", None, None),
    ]
    # Nothing is left out silently.
    assert done["notes"] == [
        "The AI model found nothing important in passages 4 to 6, so they are not covered."
    ]
    assert [c["number"] for c in done["citations"]] == [1, 9]

    shown = [
        [source["number"] for source in json.loads(request.user)["documents"][0]["sources"]]
        for request in model.requests[:3]
    ]
    assert shown == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    last = json.loads(model.requests[3].user)["documents"][0]
    assert last["notes"] == ["- The first rules [1][3].", "- The last rule [9]."]
    assert "sources" not in last


def test_result_from_notes_can_only_cite_what_the_notes_name(
    tenants, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(4))
    use_llm(ScriptedLLM("- First [1].", "- Last [4].", "Everything [1][2]."))
    url = _started(alice, org, document)
    work(limits=replace(LIMITS, part_characters=2000))
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES["model_unverified"])
    assert done["sections"] == done["citations"] == []


def test_nothing_to_summarize(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(2))
    model = use_llm(ScriptedLLM("NOT_FOUND"))
    for limits, requests in ((LIMITS, 1), (replace(LIMITS, part_characters=1000), 2)):
        url = _started(alice, org, document)
        model.requests.clear()
        work(limits=limits)
        done = _read(alice, url)
        assert (done["status"], done["sections"]) == ("succeeded", [])
        assert done["notes"] == ["The AI model found nothing to summarize."]
        assert len(model.requests) == requests


def test_test_mode_only_quotes(tenants, work, add_document) -> None:
    """The app's default: no model is connected, and consent is not needed."""
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(6), allow=False)
    for limits in (LIMITS, replace(LIMITS, part_characters=2000)):
        url = _started(alice, org, document)
        work(limits=limits)
        done = _read(alice, url)
        assert done["status"] == "succeeded"
        (section,) = done["sections"]
        assert section["text"].startswith(TEST_MODE_WORKFLOW)
        assert "Rule 1: word1" in section["text"]
        assert done["steps"][-1]["provider"] == "fake"
        assert done["steps"][-1]["prompt_tokens"] is None


# --- Compare --------------------------------------------------------------------------------------

DIFFERENCES = (
    "# What is different\n- Document 1 gives 20 days [1], but Document 2 gives 25 days [3].\n"
    "# What is the same\n- Both ask for a form [2][4]."
)


def test_comparison_of_two_documents(tenants, use_llm, work, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    old = add_document(alice, org, _paragraphs(2), name="old.txt")
    new = add_document(alice, org, _paragraphs(2, "New rule"), name="new.txt")
    model = use_llm(ScriptedLLM(DIFFERENCES))
    url = _url(org, _compare(alice, org, new, old, topic="  days of leave "))
    work()

    done = _read(alice, url)
    assert (done["type"], done["status"], done["topic"]) == (
        "compare",
        "succeeded",
        "days of leave",
    )
    # In the order of the person's choice, because the result says "Document 1".
    assert [d["filename"] for d in done["documents"]] == ["new.txt", "old.txt"]
    assert [s["heading"] for s in done["sections"]] == ["What is different", "What is the same"]
    assert [(c["number"], c["filename"]) for c in done["citations"]] == [
        (1, "new.txt"),
        (2, "new.txt"),
        (3, "old.txt"),
        (4, "old.txt"),
    ]
    assert [(s["tool"], s["action"]) for s in done["steps"]] == [
        ("compare_documents", "read"),
        ("compare_documents", "read"),
        ("compare_documents", "write"),
    ]
    assert [s["document"]["filename"] for s in done["steps"][:2]] == ["new.txt", "old.txt"]

    (request,) = model.requests
    sent = json.loads(request.user)
    assert sent["topic"] == "days of leave"
    assert [(d["name"], [s["number"] for s in d["sources"]]) for d in sent["documents"]] == [
        ("Document 1", [1, 2]),
        ("Document 2", [3, 4]),
    ]
    assert ".txt" not in model.everything_sent
    assert "days of leave" not in str(sql("SELECT * FROM workflow_steps"))


def test_long_documents_are_compared_with_notes(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    documents = [add_document(alice, org, _paragraphs(n)) for n in (3, 1, 2)]
    model = use_llm(
        ScriptedLLM(
            "- One [1].",
            "NOT_FOUND",
            "- Two [4].",
            "- Three [5][6].",
            "# What is different\nOne [1], two [4] and three [6].",
        )
    )
    url = _url(org, _compare(alice, org, *documents, topic="rules"))
    work(limits=replace(LIMITS, part_characters=2000))
    done = _read(alice, url)
    assert done["status"] == "succeeded"
    assert done["notes"] == [
        "The AI model found nothing important about the topic in passages 3 to 3 of Document 1, "
        "so they are not covered."
    ]
    # A part never mixes two documents, and every request for notes names the topic.
    parts = [json.loads(request.user) for request in model.requests[:4]]
    assert [
        (part["documents"][0]["name"], [s["number"] for s in part["documents"][0]["sources"]])
        for part in parts
    ] == [("Document 1", [1, 2]), ("Document 1", [3]), ("Document 2", [4]), ("Document 3", [5, 6])]
    assert {part["topic"] for part in parts} == {"rules"}
    last = json.loads(model.requests[4].user)
    assert [d["notes"] for d in last["documents"]] == [
        ["- One [1]."],
        ["- Two [4]."],
        ["- Three [5][6]."],
    ]


def test_nothing_about_the_topic(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    documents = [add_document(alice, org, _paragraphs(n)) for n in (1, 2)]
    use_llm(ScriptedLLM("NOT_FOUND"))
    url = _url(org, _compare(alice, org, *documents, topic="moon travel"))
    work()
    done = _read(alice, url)
    assert (done["status"], done["sections"]) == ("succeeded", [])
    assert done["notes"] == ["The AI model found nothing about this topic."]


def test_comparison_in_test_mode_quotes_each_document(tenants, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    documents = [add_document(alice, org, _paragraphs(n), allow=False) for n in (3, 4)]
    for limits in (LIMITS, replace(LIMITS, part_characters=2000)):
        url = _url(org, _compare(alice, org, *documents))
        work(limits=limits)
        done = _read(alice, url)
        assert [s["heading"] for s in done["sections"]] == ["Document 1", "Document 2"]
        assert all(s["text"].startswith(TEST_MODE_WORKFLOW) for s in done["sections"])
        assert done["notes"] == []


def test_comparison_needs_access_to_every_document(
    tenants, sent, use_llm, work, add_document, sql
) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM(DIFFERENCES))
    mine = add_document(alice, org)
    foreign = add_document(tenants.bob, tenants.org_b, "Bob's secret plan")
    forbidden = add_document(alice, org, _paragraphs(2), allow=False)
    for documents, status, code in (
        ([mine, foreign], 404, "document_not_found"),
        ([foreign, mine], 404, "document_not_found"),
        ([mine, forbidden], 409, "external_ai_not_allowed"),
    ):
        response = _compare(alice, org, *documents)
        assert (response.status_code, response.json()["code"]) == (status, code)
    assert sent == []

    # The same if a wrong ID got into the database: refused before the first document is read.
    url = _url(org, _compare(alice, org, mine, add_document(alice, org, _paragraphs(1))))
    changed = json.dumps({"document_ids": [mine, foreign]})
    sql("UPDATE workflow_runs SET input = CAST(:input AS jsonb)", input=changed)
    work()
    done = _read(alice, url)
    assert (done["error"], done["steps"]) == (MESSAGES["document_not_found"], [])
    assert model.requests == []


def test_consent_for_one_of_the_documents_is_withdrawn(
    tenants, use_llm, work, add_document
) -> None:
    """The first document may be read, but nothing may be sent once the second one is forbidden."""
    alice, org = tenants.alice, tenants.org_a
    first, second = (add_document(alice, org, _paragraphs(n)) for n in (2, 3))
    model = use_llm(
        ScriptedLLM("- One [1].", on_request=lambda n: _consent(alice, org, second, False))
    )
    url = _url(org, _compare(alice, org, first, second))
    work(limits=replace(LIMITS, part_characters=2000))
    assert _read(alice, url)["error"] == MESSAGES["external_ai_not_allowed"]
    assert "Document 2" not in model.requests[0].user
    assert len(model.requests) == 1


def test_documents_are_too_long_together(tenants, sent, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    documents = [add_document(alice, org, text) for text in (LEAVE, "Another text")]
    sql("UPDATE document_chunks SET content = repeat('x', 150001)")
    assert _summarize(alice, org, documents[0]).status_code == 201
    sql("DELETE FROM workflow_runs")
    assert _compare(alice, org, *documents).json()["code"] == "documents_too_long"


@pytest.mark.parametrize(
    "body",
    [
        {"document_ids": [str(UUID(int=1))]},
        {"document_ids": [str(UUID(int=1))] * 2},
        {"document_ids": [str(UUID(int=n)) for n in range(4)]},
        {"document_ids": [str(UUID(int=n)) for n in range(2)], "topic": "x"},
        {"document_ids": [str(UUID(int=n)) for n in range(2)], "topic": "x" * 301},
        {"document_ids": [str(UUID(int=n)) for n in range(2)], "topic": "two\nlines"},
        {"document_ids": [str(UUID(int=n)) for n in range(2)], "topic": "nul \x00"},
        {"document_ids": [str(UUID(int=n)) for n in range(2)], "model": "another"},
    ],
)
def test_arguments_of_a_comparison_are_checked_strictly(tenants, sent, body) -> None:
    url = f"{_org(tenants.org_a)}/workflows/compare/runs"
    assert tenants.alice.http.post(url, json=body).status_code == 422
    assert sent == []


# --- Report ---------------------------------------------------------------------------------------

SICK = "Sick employees send a note to their manager on the third day"
TRAINS = "Employees book trains and hotels with the travel office"


def test_report_from_several_searches(tenants, use_llm, work, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org, LEAVE, name="leave.txt")
    add_document(alice, org, SICK, name="sick.txt")
    model = use_llm(
        ScriptedLLM(
            "1. Sick employees and their manager\n2. sick employees and their manager",
            "# Overview\nLeave is paid [1].\n# Sick notes\nOn the third day [2].\n"
            "# What was not found\nNothing about pensions.",
        )
    )
    url = _url(org, _report(alice, org, "paid leave every year"))
    work()

    done = _read(alice, url)
    assert (done["type"], done["status"]) == ("report", "succeeded")
    assert (done["topic"], done["documents"]) == ("paid leave every year", [])
    assert [s["heading"] for s in done["sections"]] == [
        "Overview",
        "Sick notes",
        "What was not found",
    ]
    assert [(c["filename"], c["snippet"]) for c in done["citations"]] == [
        ("leave.txt", LEAVE),
        ("sick.txt", SICK),
    ]
    assert done["notes"] == [
        "Only the passages that fit the topic best were read (2), not whole documents. "
        "What is missing here can still be in them."
    ]
    assert [(s["tool"], s["action"], s["search"]) for s in done["steps"]] == [
        ("create_report", "plan", None),
        ("search_documents", "search", "paid leave every year"),
        ("search_documents", "search", "Sick employees and their manager"),
        ("create_report", "write", None),
    ]

    # The searches were chosen before the model saw any document.
    plan, write = model.requests
    assert json.loads(plan.user) == {"topic": "paid leave every year"}
    assert [s["text"] for s in json.loads(write.user)["sources"]] == [LEAVE, SICK]
    assert ".txt" not in model.everything_sent
    # The log, which is not private, has no words of the topic or the searches.
    logged = str(sql("SELECT * FROM workflow_steps"))
    assert "Sick" not in logged
    assert "leave" not in logged


def test_report_searches_only_what_this_person_may_use(
    tenants, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(tenants.bob, tenants.org_b, f"{LEAVE} at Bob's company")
    add_document(alice, org, f"{LEAVE} in the secret plan", allow=False)
    add_document(alice, org, LEAVE)
    model = use_llm(ScriptedLLM(LEAVE, "# Overview\nTwenty days [1]."))
    url = _url(org, _report(alice, org, LEAVE))
    work()
    done = _read(alice, url)
    assert done["status"] == "succeeded"
    assert [s["text"] for s in json.loads(model.requests[1].user)["sources"]] == [LEAVE]
    assert "Bob" not in model.everything_sent
    assert "secret" not in model.everything_sent
    assert done["notes"][1:] == [
        "Not searched, because external AI is not allowed: 1 of 2 documents."
    ]


def test_suggested_searches_are_only_words(tenants, use_llm, work, add_document, sql) -> None:
    """Whatever the model replies, the only thing that happens is a limited number of searches."""
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org)
    plan = [
        "Here is what I will do:",
        "1; DROP TABLE documents; --",
        "run_python(print(1))",
        "SELECT * FROM users & | ! <->",
        "x" * 301,
        "another search",
        "one too many",
    ]
    use_llm(ScriptedLLM("\n".join(plan), "# Overview\nTwenty days [1]."))
    url = _url(org, _report(alice, org, LEAVE))
    work()
    done = _read(alice, url)
    assert done["status"] == "succeeded"
    assert [s["search"] for s in done["steps"] if s["search"]] == [
        LEAVE,
        plan[1],
        plan[2],
        plan[3],
        plan[5],
    ]
    assert len(sql("SELECT * FROM documents")) == 1


@pytest.mark.parametrize("plan", ["", "NOT_FOUND", "[7] [1-3]"])
def test_a_useless_plan_does_not_stop_the_report(
    tenants, use_llm, work, add_document, plan
) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org)
    use_llm(ScriptedLLM(plan, "# Overview\nTwenty days [1]."))
    url = _url(org, _report(alice, org, LEAVE))
    work()
    assert _read(alice, url)["sections"] == [{"heading": "Overview", "text": "Twenty days [1]."}]


def test_report_without_anything_to_read(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM("quantum physics"))

    def notes(topic: str) -> list[str]:
        model.requests.clear()
        url = _url(org, _report(alice, org, topic))
        work()
        done = _read(alice, url)
        assert (done["status"], done["sections"]) == ("succeeded", [])
        return done["notes"]

    add_document(alice, org, SICK, allow=False)
    excluded = "Not searched, because external AI is not allowed: 1 of {} documents."
    assert notes("sick notes") == [
        "There is no document that could be searched.",
        excluded.format(1),
    ]
    assert model.requests == []

    add_document(alice, org, LEAVE)
    assert notes("rocket engines") == [
        "The search found nothing about this topic.",
        excluded.format(2),
    ]
    assert len(model.requests) == 1  # nothing to write about

    use_llm(ScriptedLLM("leave", "NOT_FOUND"))
    assert notes(LEAVE)[0] == "The AI model found nothing about this topic."


def test_consent_withdrawn_after_the_last_search(
    tenants, use_llm, work, add_document, monkeypatch
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    model = use_llm(ScriptedLLM("leave", "# Overview\nTwenty days [1]."))
    from app.workflows import tools

    titles = tools.document_titles

    def withdraw(*args):
        _consent(alice, org, document, False)
        return titles(*args)

    monkeypatch.setattr(tools, "document_titles", withdraw)
    url = _url(org, _report(alice, org, LEAVE))
    work()
    assert _read(alice, url)["error"] == MESSAGES["external_ai_not_allowed"]
    assert len(model.requests) == 1  # only the plan, which contains no text of a document


def test_removed_member_gets_no_report(tenants, carol, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org)
    member = f"{_org(org)}/members/{carol.id}"
    model = use_llm(ScriptedLLM("leave", on_request=lambda n: alice.http.delete(member)))
    url = _url(org, _report(carol, org, LEAVE))
    work()
    alice.add_member(org, carol.email)
    done = _read(carol, url)
    assert done["error"] == MESSAGES["not_a_member"]
    assert [s["action"] for s in done["steps"]] == ["plan"]
    assert len(model.requests) == 1


def test_report_reads_passages_so_long_documents_are_fine(
    tenants, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org, _paragraphs(12))
    model = use_llm(ScriptedLLM("word1", "# Overview\nRules [1]."))
    url = _url(org, _report(alice, org, "Rule word1"))
    work(limits=replace(LIMITS, characters=2000, report_passages=1))
    assert _read(alice, url)["status"] == "succeeded"
    assert len(json.loads(model.requests[1].user)["sources"]) == 1


def test_report_in_test_mode(tenants, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    add_document(alice, org, SICK, allow=False)
    add_document(alice, org, TRAINS, allow=False)
    url = _url(org, _report(alice, org, "sick employees manager day and book trains hotels"))
    work()
    done = _read(alice, url)
    assert [s["search"] for s in done["steps"] if s["search"]] == [
        "sick employees manager day and book trains hotels",
        "sick employees manager day",
        "book trains hotels",
    ]
    (section,) = done["sections"]
    assert section["text"].startswith(TEST_MODE_WORKFLOW)
    assert SICK in section["text"]
    assert TRAINS in section["text"]


@pytest.mark.parametrize("body", [{}, {"topic": "  x "}, {"topic": "leave", "document_ids": []}])
def test_arguments_of_a_report_are_checked_strictly(tenants, sent, body) -> None:
    url = f"{_org(tenants.org_a)}/workflows/report/runs"
    assert tenants.alice.http.post(url, json=body).status_code == 422
    assert sent == []


# --- What is refused at the start -----------------------------------------------------------------


def test_start_is_refused_for_documents_that_cannot_be_used(
    tenants, sent, use_llm, add_document, sql
) -> None:
    alice, org = tenants.alice, tenants.org_a
    use_llm(ScriptedLLM())
    foreign = add_document(tenants.bob, tenants.org_b)
    ready = add_document(alice, org)
    forbidden = add_document(alice, org, _paragraphs(2), allow=False)
    unfinished = alice.http.post(
        f"{_org(org)}/documents", files={"file": ("new.txt", b"Not processed yet")}
    ).json()["id"]
    _consent(alice, org, unfinished, True)

    refused = {
        str(uuid4()): (404, "document_not_found"),
        foreign: (404, "document_not_found"),
        unfinished: (409, "document_not_ready"),
        forbidden: (409, "external_ai_not_allowed"),
    }
    for document, (status, code) in refused.items():
        response = _summarize(alice, org, document)
        assert (response.status_code, response.json()["code"]) == (status, code)
        assert response.json()["detail"] == MESSAGES[code]

    # Too long: refused completely, instead of a summary of only the first part.
    find = "(SELECT id FROM document_chunks WHERE document_id = :id)"
    sql(f"UPDATE document_chunks SET content = repeat('x', 300000) WHERE id = {find}", id=ready)
    assert _summarize(alice, org, ready).status_code == 201
    sql("DELETE FROM workflow_runs")
    sql(f"UPDATE document_chunks SET content = repeat('x', 300001) WHERE id = {find}", id=ready)
    assert _summarize(alice, org, ready).json()["code"] == "documents_too_long"
    assert len(sent) == 1
    assert sql("SELECT * FROM workflow_runs") == []


def test_more_passages_than_citations_can_count(tenants, sent, add_document, sql) -> None:
    """A number with four digits is a year and not a source."""
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    sql(
        "INSERT INTO document_chunks (id, organization_id, document_id, chunk_index, content, "
        "embedding) SELECT gen_random_uuid(), organization_id, document_id, n, 'x', embedding "
        "FROM document_chunks, generate_series(1, 900) AS n"
    )
    assert _summarize(alice, org, document).json()["code"] == "documents_too_long"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"document_id": "not-an-id"},
        {"document_id": str(UUID(int=1)), "sql": "DROP TABLE users"},
        {"document_id": [str(UUID(int=1))]},
    ],
)
def test_arguments_are_checked_strictly(tenants, sent, body) -> None:
    url = f"{_org(tenants.org_a)}/workflows/summarize/runs"
    assert tenants.alice.http.post(url, json=body).status_code == 422
    assert sent == []


def test_there_are_no_other_workflows(tenants) -> None:
    url = f"{_org(tenants.org_a)}/workflows/shell/runs"
    assert tenants.alice.http.post(url, json={"command": "ls"}).status_code == 404


def test_the_tools_are_a_closed_list() -> None:
    assert set(TOOLS) == {
        "search_documents",
        "summarize_document",
        "compare_documents",
        "create_report",
    }
    # Both are refused before anything is touched, so no run is needed here.
    with pytest.raises(WorkflowError):
        call_tool(None, "run_python", {"code": "print(1)"})
    with pytest.raises(WorkflowError) as error:
        call_tool(None, "summarize_document", {"document_id": "secret words"})
    assert error.value.__suppress_context__


# --- Permission while it is running ---------------------------------------------------------------


def test_document_of_another_organization_is_out_of_reach(
    tenants, sent, use_llm, work, add_document, sql
) -> None:
    """Even if a wrong ID got into the database, past all checks of the API."""
    alice, org = tenants.alice, tenants.org_a
    secret = add_document(tenants.bob, tenants.org_b, "Bob's secret plan")
    model = use_llm(ScriptedLLM())
    url = _started(alice, org, add_document(alice, org))
    changed = json.dumps({"document_id": secret})
    sql("UPDATE workflow_runs SET input = CAST(:input AS jsonb)", input=changed)
    work()
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES["document_not_found"])
    assert model.requests == []
    assert done["documents"] == [{"id": secret, "filename": None}]  # not even its name


def test_consent_withdrawn_before_the_worker_starts(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    model = use_llm(ScriptedLLM())
    url = _started(alice, org, document)
    _consent(alice, org, document, False)
    work()
    assert _read(alice, url)["error"] == MESSAGES["external_ai_not_allowed"]
    assert model.requests == []


def test_consent_is_read_again_before_every_request(tenants, use_llm, work, add_document) -> None:
    """It also shows that nothing is locked while the model works: this would wait forever."""
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(4))
    model = use_llm(
        ScriptedLLM(
            "- Rule [1].",
            on_request=lambda number: _consent(alice, org, document, False),
        )
    )
    url = _started(alice, org, document)
    work(limits=replace(LIMITS, part_characters=1000))
    done = _read(alice, url)
    assert done["error"] == MESSAGES["external_ai_not_allowed"]
    assert len(model.requests) == 1
    assert done["steps"][-1]["status"] == "failed"
    assert done["steps"][-1]["provider"] is None  # this step sent nothing


@pytest.mark.parametrize("disabled", ["check_documents", "drop_revoked"])
def test_one_broken_check_of_consent_is_not_enough(
    tenants, use_llm, work, add_document, monkeypatch, disabled
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(2))
    model = use_llm(
        ScriptedLLM("- Rule [1].", on_request=lambda number: _consent(alice, org, document, False))
    )
    url = _started(alice, org, document)
    if disabled == "check_documents":
        monkeypatch.setattr("app.workflows.execution.check_documents", lambda *a, **k: None)
    else:
        monkeypatch.setattr("app.workflows.execution.drop_revoked", lambda db, context, c: c)
    work(limits=replace(LIMITS, part_characters=1000))
    assert _read(alice, url)["error"] == MESSAGES["external_ai_not_allowed"]
    assert len(model.requests) == 1


@pytest.mark.parametrize("told", ["fake", "scripted"])
def test_worker_with_another_provider_refuses(tenants, use_llm, work, add_document, told) -> None:
    """If only one container was restarted after a change, the page and the worker disagree."""
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)  # with consent, so only this check is left
    external = ScriptedLLM()
    models = {"fake": FakeProvider(), "scripted": external}
    use_llm(models.pop(told))
    url = _started(alice, org, document)
    use_llm(*models.values())
    work()
    done = _read(alice, url)
    assert (done["error"], done["steps"]) == (MESSAGES["provider_changed"], [])
    assert external.requests == []


def test_passages_without_consent_are_never_sent(tenants, use_llm, work, add_document, sql) -> None:
    """The last protection, if every check of the database were broken: the passage itself knows."""
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, allow=False)
    url = _started(alice, org, document)  # still in test mode, where consent is not needed
    model = use_llm(ScriptedLLM())
    sql("UPDATE workflow_runs SET provider = 'scripted'")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.workflows.execution.check_documents", lambda *a, **k: None)
        patch.setattr("app.workflows.execution.drop_revoked", lambda db, context, c: c)
        work()
    assert model.requests == []
    assert _read(alice, url)["error"] == MESSAGES["workflow_failed"]


def test_document_deleted_while_it_is_read(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(2))
    model = use_llm(
        ScriptedLLM(
            "- Rule [1].",
            on_request=lambda n: alice.http.delete(f"{_org(org)}/documents/{document}"),
        )
    )
    url = _started(alice, org, document)
    work(limits=replace(LIMITS, part_characters=1000))
    done = _read(alice, url)
    assert done["error"] == MESSAGES["document_not_found"]
    assert len(model.requests) == 1
    assert done["documents"][0]["filename"] is None


def test_result_keeps_no_passage_of_a_deleted_document(
    tenants, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    use_llm(ScriptedLLM())
    url = _started(alice, org, document)
    work()
    assert _read(alice, url)["citations"][0]["snippet"] == LEAVE
    alice.http.delete(f"{_org(org)}/documents/{document}")
    (citation,) = _read(alice, url)["citations"]
    assert citation["snippet"] is citation["filename"] is None


@pytest.fixture
def carol(tenants, new_user):
    """A second member of Org A."""
    # The same database, but `new_user` has its own app: fine, because only its login is used.
    carol = new_user("carol")
    carol.http.app = tenants.alice.http.app
    carol.http._transport.app = tenants.alice.http.app
    assert tenants.alice.add_member(tenants.org_a, carol.email).status_code == 201
    return carol


def test_removed_member_gets_nothing_more(tenants, carol, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(2))
    member = f"{_org(org)}/members/{carol.id}"
    model = use_llm(ScriptedLLM("- Rule [1].", on_request=lambda n: alice.http.delete(member)))

    first = _started(carol, org, document)
    work(limits=replace(LIMITS, part_characters=1000))  # removed during the first of two parts
    assert len(model.requests) == 1

    assert alice.add_member(org, carol.email).status_code == 201
    assert _read(carol, first)["error"] == MESSAGES["not_a_member"]
    second = _started(carol, org, document)
    alice.http.delete(member)  # removed before the worker starts
    work()
    assert len(model.requests) == 1
    alice.add_member(org, carol.email)
    done = _read(carol, second)
    assert (done["error"], done["steps"]) == (MESSAGES["not_a_member"], [])


# --- Private to the person who started it ---------------------------------------------------------


def test_nobody_else_can_see_or_delete_a_run(tenants, carol, work, add_document) -> None:
    alice, bob, org = tenants.alice, tenants.bob, tenants.org_a
    document = add_document(alice, org)
    url = _started(carol, org, document)
    work()
    run_id = url.rsplit("/", 1)[1]
    # Alice owns the organization, and Bob is an outsider. For both, the run does not exist.
    attempts = [
        alice.http.get(url),
        alice.http.delete(url),
        bob.http.get(url),
        bob.http.delete(url),
        bob.http.get(f"{_org(tenants.org_b)}/workflow-runs/{run_id}"),
        bob.http.get(f"{_org(org)}/workflow-runs"),
        _summarize(bob, org, document),
    ]
    assert [response.status_code for response in attempts] == [404] * 7
    assert _read(alice, f"{_org(org)}/workflow-runs") == []
    (listed,) = _read(carol, f"{_org(org)}/workflow-runs")
    assert listed["id"] == run_id
    assert "sections" not in listed
    assert _read(carol, url)["status"] == "succeeded"


def test_database_isolates_runs_and_steps(tenants, carol, work, add_document) -> None:
    """Without the filters of our code: only row-level security is left."""
    alice, bob, org = tenants.alice, tenants.bob, UUID(tenants.org_a)
    _started(carol, tenants.org_a, add_document(alice, tenants.org_a))
    work()

    def visible(table, organization_id, user_id) -> int:
        with tenant_session(organization_id, user_id) as db:
            return len(db.scalars(select(table)).all())

    assert visible(WorkflowRun, org, carol.id) == 1
    assert visible(WorkflowRun, org, alice.id) == 0
    assert visible(WorkflowRun, org, None) == 0
    assert visible(WorkflowRun, UUID(tenants.org_b), bob.id) == 0
    assert visible(WorkflowRun, UUID(tenants.org_b), carol.id) == 0
    # The log has no text, so the dashboard may add it up for the whole organization.
    assert visible(WorkflowStep, org, alice.id) == 2
    assert visible(WorkflowStep, UUID(tenants.org_b), bob.id) == 0

    def insert(organization_id, user_id, row) -> None:
        with tenant_session(organization_id, user_id) as db:
            db.add(row)
            db.commit()

    for_carol = {
        "workflow_type": "summarize",
        "provider": "fake",
        "input": {},
        "due_at": "2030-01-01",
    }
    with pytest.raises(DBAPIError, match="row-level security"):  # in somebody else's name
        insert(org, alice.id, WorkflowRun(organization_id=org, initiated_by=carol.id, **for_carol))


def test_step_cannot_belong_to_a_run_of_another_organization(
    tenants, work, add_document, sql
) -> None:
    url = _started(tenants.alice, tenants.org_a, add_document(tenants.alice, tenants.org_a))
    with pytest.raises(IntegrityError, match="fk_workflow_steps_run"):
        sql(
            "INSERT INTO workflow_steps (id, organization_id, run_id, position, tool, action, "
            "status, details) VALUES (gen_random_uuid(), :org, :run, 9, 'search_documents', "
            "'search', 'running', '{}')",
            org=tenants.org_b,
            run=url.rsplit("/", 1)[1],
        )


def test_message_with_wrong_names_does_nothing(
    tenants, carol, sent, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM())
    url = _started(alice, org, add_document(alice, org))
    organization_id, user_id, run_id = sent[0]
    work(message=(organization_id, carol.id, run_id))
    work(message=(UUID(tenants.org_b), tenants.bob.id, run_id))
    work(message=(UUID(tenants.org_b), user_id, run_id))
    work(message=(organization_id, user_id, uuid4()))
    assert model.requests == []
    assert _read(alice, url)["status"] == "queued"


# --- Only once, and nothing lasts forever ---------------------------------------------------------


def test_one_unfinished_run_per_person(tenants, carol, sent, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    url = _started(alice, org, document)
    second = _summarize(alice, org, document)
    assert (second.status_code, second.json()["code"]) == (409, "workflow_running")
    assert len(sent) == 1
    _started(carol, org, document)  # does not stop anybody else
    work(message=sent[0])
    _started(alice, org, document)

    # Deleting an unfinished run makes room as well.
    newest = _read(alice, f"{_org(org)}/workflow-runs")[0]["id"]
    assert alice.http.delete(f"{_org(org)}/workflow-runs/{newest}").status_code == 204
    _started(alice, org, document)
    assert _read(alice, url)["status"] == "succeeded"


def test_duplicate_message_does_not_repeat_anything(
    tenants, use_llm, work, add_document, sql
) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM())
    model.on_request = lambda number: work()  # the same message again, in the middle of the work
    url = _started(alice, org, add_document(alice, org))
    work()
    work()
    assert len(model.requests) == 1
    assert _read(alice, url)["status"] == "succeeded"
    assert len(sql("SELECT * FROM workflow_steps")) == 2


@pytest.mark.parametrize("code", ["model_quota_exceeded", "model_timeout", "model_unavailable"])
def test_failed_request_is_not_repeated(tenants, use_llm, work, add_document, sql, code) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM(LLMError(code)))
    url = _started(alice, org, add_document(alice, org))
    work()
    assert runs.sweep_runs() == 0
    work()
    assert len(model.requests) == 1
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES[code])
    step = done["steps"][-1]
    assert (step["status"], step["error"]) == ("failed", MESSAGES[code])
    assert step["provider"] == "scripted"  # it was asked, and that counts
    assert _summarize(alice, org, done["documents"][0]["id"]).status_code == 201


def test_bug_or_broken_service_ends_the_run(tenants, use_llm, work, add_document, caplog) -> None:
    alice, org = tenants.alice, tenants.org_a
    use_llm(ScriptedLLM(RuntimeError("database password: hunter2")))
    url = _started(alice, org, add_document(alice, org))
    work()
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES["workflow_failed"])
    assert "hunter2" not in str(done)


def _overdue(sql, *, minutes_old: int = 5) -> None:
    sql(
        "UPDATE workflow_runs SET due_at = now() - interval '1 second', "
        "created_at = now() - make_interval(mins => :minutes)",
        minutes=minutes_old,
    )


def test_lost_message_is_sent_again(tenants, sent, work, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    url = _started(alice, org, add_document(alice, org))
    assert runs.sweep_runs() == 0  # not yet
    _overdue(sql)
    assert runs.sweep_runs() == 1
    assert runs.sweep_runs() == 0  # one message is enough for the next minutes
    assert sent == [sent[0]] * 2
    work()
    assert _read(alice, url)["status"] == "succeeded"


def test_run_that_waited_for_an_hour_is_given_up(tenants, sent, work, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    url = _started(alice, org, add_document(alice, org))
    _overdue(sql, minutes_old=61)
    assert runs.sweep_runs() == 0
    work()  # the message arrives after all
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES["not_started"])
    assert done["steps"] == []


def test_dead_worker_ends_the_run_and_is_not_replaced(
    tenants, sent, use_llm, work, add_document, sql
) -> None:
    alice, org = tenants.alice, tenants.org_a

    def everybody_thinks_it_died(number: int) -> None:
        _overdue(sql)
        assert runs.sweep_runs() == 0
        done = _read(alice, url)
        assert (done["status"], done["error"]) == ("failed", MESSAGES["interrupted"])
        assert [step["status"] for step in done["steps"]] == ["succeeded", "failed"]

    model = use_llm(ScriptedLLM("- Rule [1].", on_request=everybody_thinks_it_died))
    url = _started(alice, org, add_document(alice, org, _paragraphs(2)))
    # This worker was only slow. It may not go on, and may not replace the error with a result.
    work(limits=replace(LIMITS, part_characters=1000))
    assert len(model.requests) == 1
    assert len(sent) == 1
    done = _read(alice, url)
    assert (done["status"], done["sections"]) == ("failed", [])


def test_deleting_a_running_workflow_stops_it(tenants, use_llm, work, add_document, sql) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM("- Rule [1].", on_request=lambda n: alice.http.delete(url)))
    url = _started(alice, org, add_document(alice, org, _paragraphs(3)))
    work(limits=replace(LIMITS, part_characters=1000))
    assert len(model.requests) == 1
    assert alice.http.get(url).status_code == 404
    # The log stays, because the request was made.
    read, notes = sql("SELECT * FROM workflow_steps ORDER BY position")
    assert read["run_id"] is notes["run_id"] is None
    assert (notes["status"], notes["prompt_tokens"]) == ("succeeded", 1000)
    assert str(notes["organization_id"]) == org


def test_start_succeeds_while_the_queue_is_down(tenants, monkeypatch, add_document) -> None:
    from worker.celery_app import celery_app

    def broken(*args, **kwargs):
        raise ConnectionError("Redis is down")

    monkeypatch.setattr(celery_app, "send_task", broken)
    url = _started(tenants.alice, tenants.org_a, add_document(tenants.alice, tenants.org_a))
    assert _read(tenants.alice, url)["status"] == "queued"  # the sweep sends it later


def test_message_goes_to_the_worker_that_has_the_key(tenants, monkeypatch, add_document) -> None:
    from worker.celery_app import celery_app

    messages = []
    monkeypatch.setattr(celery_app, "send_task", lambda *a, **k: messages.append((a, k)))
    url = _started(tenants.alice, tenants.org_a, add_document(tenants.alice, tenants.org_a))
    ((name,), options) = messages[-1]
    assert name == "workflows.run"
    assert options["queue"] == "workflows"
    assert options["args"] == [tenants.org_a, str(tenants.alice.id), url.rsplit("/", 1)[1]]


# --- Limits ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "code", "requests"),
    [
        ({"requests": 2}, "request_limit", 2),
        ({"steps": 3}, "step_limit", 2),
        ({"tokens": 7000}, "token_limit", 2),  # each request counts 1,100, plus what is expected
        ({"seconds": 0}, "time_limit", 0),
        ({"characters": 2000}, "documents_too_long", 0),
    ],
)
def test_limits_end_a_run(tenants, use_llm, work, add_document, limit, code, requests) -> None:
    alice, org = tenants.alice, tenants.org_a
    model = use_llm(ScriptedLLM(*(f"- Rule [{n}]." for n in range(1, 6))))
    url = _started(alice, org, add_document(alice, org, _paragraphs(5)))
    work(limits=replace(LIMITS, part_characters=1000, **limit))
    done = _read(alice, url)
    assert (done["status"], done["error"]) == ("failed", MESSAGES[code])
    assert len(model.requests) == requests


def test_unknown_token_counts_use_an_estimate(tenants, use_llm, work, add_document) -> None:
    alice, org = tenants.alice, tenants.org_a

    class Silent(ScriptedLLM):
        def generate(self, request):
            return replace(super().generate(request), input_tokens=None, output_tokens=None)

    model = use_llm(Silent(*(f"- Rule [{n}]." for n in range(1, 6))))
    url = _started(alice, org, add_document(alice, org, _paragraphs(5)))
    work(limits=replace(LIMITS, part_characters=1000, tokens=12_000))
    assert _read(alice, url)["error"] == MESSAGES["token_limit"]
    assert len(model.requests) == 2


# --- The log --------------------------------------------------------------------------------------


def test_log_says_who_did_what_but_contains_no_text(
    tenants, use_llm, work, add_document, sql, caplog
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, "The secret code word is Pangolin.", name="Budget.txt")
    use_llm(ScriptedLLM("A code word [1].", "Invented by Zebra Ltd [7]."))
    first = _started(alice, org, document)
    caplog.set_level(logging.INFO, logger="app")
    work()
    second = _started(alice, org, document)
    use_llm(ScriptedLLM("Invented by Zebra Ltd [7]."))
    work()
    assert _read(alice, first)["status"] == "succeeded"
    assert _read(alice, second)["error"] == MESSAGES["model_unverified"]

    steps = sql("SELECT * FROM workflow_steps ORDER BY created_at")
    assert [(s["tool"], s["action"], s["status"]) for s in steps] == [
        ("summarize_document", "read", "succeeded"),
        ("summarize_document", "write", "succeeded"),
        ("summarize_document", "read", "succeeded"),
        ("summarize_document", "write", "failed"),
    ]
    assert {s["user_id"] for s in steps} == {alice.id}
    assert {str(s["organization_id"]) for s in steps} == {org}
    assert all(s["duration_ms"] is not None for s in steps)

    records = [r for r in caplog.records if r.message == "workflow step finished"]
    assert [(r.tool, r.action, r.status) for r in records] == [
        (s["tool"], s["action"], s["status"]) for s in steps
    ]
    assert {(r.user_id, str(r.organization_id)) for r in records} == {(alice.id, org)}

    logged = str(steps) + "".join(str(vars(record)) for record in caplog.records)
    for private in ("Pangolin", "code word", "Zebra", "Budget", "alice"):
        assert private not in logged

    audit = sql("SELECT * FROM audit_logs WHERE action = 'workflow.started' ORDER BY created_at")
    assert [(a["actor_id"], a["resource_id"]) for a in audit] == [
        (alice.id, first.rsplit("/", 1)[1]),
        (alice.id, second.rsplit("/", 1)[1]),
    ]


def test_cost_is_estimated_only_with_prices(
    tenants, use_llm, work, add_document, sql, monkeypatch
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org)
    use_llm(ScriptedLLM())
    _started(alice, org, document)
    work()
    monkeypatch.setattr(get_settings(), "llm_input_price_per_million", 1)
    monkeypatch.setattr(get_settings(), "llm_output_price_per_million", 10)
    _started(alice, org, document)
    work()
    costs = sql("SELECT estimated_cost_usd FROM workflow_steps WHERE action = 'write'")
    assert sorted(str(row["estimated_cost_usd"]) for row in costs) == ["0.00200000", "None"]


def test_dashboard_counts_the_requests_but_no_questions(
    tenants, carol, use_llm, work, add_document
) -> None:
    alice, org = tenants.alice, tenants.org_a
    document = add_document(alice, org, _paragraphs(2))

    def models() -> list[dict]:
        stats = _read(alice, f"{_org(org)}/analytics?days=7&utc_offset_minutes=0")
        assert stats["real_ai"]["questions"] == stats["test_mode"]["questions"] == 0
        return stats["models"]

    url = _started(carol, org, document)
    work()  # in test mode
    assert models() == []
    use_llm(ScriptedLLM("- Rule [1].", "- Rule [2].", "Rules [7]."))
    failed = _started(carol, org, document)
    work(limits=replace(LIMITS, part_characters=1000))
    assert _read(carol, failed)["status"] == "failed"
    carol.http.delete(url)
    carol.http.delete(failed)  # the requests were made, whatever happens to the result
    (model,) = models()
    assert (model["provider"], model["requests"], model["failed"]) == ("scripted", 3, 1)
    assert (model["prompt_tokens"], model["completion_tokens"]) == (3000, 300)
    assert (model["estimated_cost_usd"], model["answers_without_cost"]) == (None, 3)
    other = _read(tenants.bob, f"{_org(tenants.org_b)}/analytics?days=7&utc_offset_minutes=0")
    assert other["models"] == []


def test_sweep_function_is_not_public(sql) -> None:
    (row,) = sql(
        "SELECT has_function_privilege('public', 'app_sweep_workflow_runs(integer)', 'execute') "
        "AS allowed"
    )
    assert row["allowed"] is False
    with get_sessionmaker()() as db:  # the app itself may use it
        assert db.execute(text("SELECT * FROM app_sweep_workflow_runs(1)")).all() == []
