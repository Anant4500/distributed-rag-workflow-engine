"""Questions about several documents, with the real embedding model and the app's own pipeline.

The model runs locally and gives the same numbers every time. These few questions make sure that
known mistakes do not come back. How good the search is in general is measured by the evaluation.
"""

from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.services import ingestion
from app.services.chat import NOT_SUPPORTED_ANSWER
from app.services.embeddings import get_embedder
from app.services.storage import DocumentStorage
from tests.documents import HANDBOOK, LAB, LEAVE_POLICY, PROJECTS

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]

POLICIES = "What are the HR policies and benefits for an employee?"
# Question, the document that must come first, and a text that its passage must contain.
QUESTIONS = [
    (POLICIES, "handbook.txt", "3. HR POLICIES & EMPLOYEE BENEFITS"),
    ("What are the key projects?", "handbook.txt", PROJECTS),
    ("What is Project Helios?", "handbook.txt", PROJECTS),
    ("What is Project Monsoon?", "handbook.txt", PROJECTS),
]


@pytest.fixture
def ask(tenants, monkeypatch, sql):
    """Alice's organization has three documents, Bob's has one. Returns the answer, its sources as
    (filename, passage), and everything that was found, best first."""
    sent = []
    monkeypatch.setattr(ingestion, "send_job", lambda *message: sent.append(message))
    for user, org, name, content in (
        (tenants.alice, tenants.org_a, "leave-policy.txt", LEAVE_POLICY),
        (tenants.alice, tenants.org_a, "lab.txt", LAB),
        (tenants.alice, tenants.org_a, "handbook.txt", HANDBOOK),
        (tenants.bob, tenants.org_b, "other.txt", "The canteen serves soup on Mondays."),
    ):
        response = user.http.post(
            f"/api/v1/organizations/{org}/documents", files={"file": (name, content.encode())}
        )
        assert response.status_code == 201, response.text
    for message in sent:
        ingestion.process_job(*message, DocumentStorage(get_settings()), get_embedder)

    def run(question: str, *, user=tenants.alice, org=tenants.org_a) -> SimpleNamespace:
        chats = f"/api/v1/organizations/{org}/conversations"
        chat = user.http.post(chats, json={"title": "Test"}).json()["id"]
        response = user.http.post(f"{chats}/{chat}/messages", json={"question": question})
        assert response.status_code == 201, response.text
        answer = response.json()[1]
        found = sql(
            "SELECT d.filename, c.content FROM usage_logs u, "
            "jsonb_array_elements(u.retrieved) WITH ORDINALITY AS r(used, rank) "
            "JOIN document_chunks c ON c.id = (r.used->>'chunk_id')::uuid "
            "JOIN documents d ON d.id = c.document_id "
            "WHERE u.id = (SELECT id FROM usage_logs ORDER BY created_at DESC LIMIT 1) "
            "ORDER BY r.rank"
        )
        return SimpleNamespace(
            text=answer["content"],
            sources=[(c["filename"], c["snippet"]) for c in answer["citations"]],
            found=[tuple(row) for row in found],
        )

    return run


@pytest.fixture
def sql(owner_engine):
    from sqlalchemy import text

    def run(statement: str):
        with owner_engine.begin() as conn:
            return conn.execute(text(statement)).all()

    return run


@pytest.mark.parametrize("mode", ["vector", "keyword", "hybrid"])
def test_right_document_and_passage_come_first(ask, monkeypatch, mode) -> None:
    monkeypatch.setattr(get_settings(), "retrieval_mode", mode)
    for question, filename, passage in QUESTIONS:
        best = ask(question).found[0]
        assert best[0] == filename, question
        assert passage in best[1], question

    # Two documents answer this one: both must come before everything else, in either order.
    first, second = ask("What is the leave policy?").found[:2]
    assert {first[0], second[0]} == {"handbook.txt", "leave-policy.txt"}
    assert "3.2 Leave and Time Off" in first[1] + second[1]


def test_answers_quote_and_cite_the_right_document(ask) -> None:
    projects = ask("What are the key projects?")
    assert projects.sources == [("handbook.txt", PROJECTS)]  # nothing about expenses
    assert "Project Helios" in projects.text
    assert "Project Monsoon" in projects.text

    policies = ask(POLICIES)
    assert [name for name, _ in policies.sources] == ["handbook.txt"]
    assert "3.1 Remote and Hybrid Work Policy" in policies.text
    assert "- Sick Leave: 11 days" in policies.text
    assert LEAVE_POLICY in [content for _, content in policies.found]  # found too, but not first


def test_both_sides_of_a_disagreement_are_shown_with_their_sources(ask) -> None:
    for question in (
        "What is the leave policy?",
        "How many days of annual leave do employees get?",
    ):
        answer = ask(question)
        for filename, claim in (
            ("leave-policy.txt", "20 days per year"),
            ("handbook.txt", "Annual Paid Leave: 25 days"),
        ):
            assert claim in answer.text
            (passage,) = [content for name, content in answer.sources if name == filename]
            assert claim in passage
        assert {name for name, _ in answer.sources} == {"leave-policy.txt", "handbook.txt"}


def test_questions_without_an_answer(ask) -> None:
    unrelated = ask("What is the capital of France?")
    assert (unrelated.text, unrelated.sources, unrelated.found) == (NOT_SUPPORTED_ANSWER, [], [])
    # Close to the topic, so the search finds something. Test mode must not call it an answer.
    assert "which may not answer it" in ask("What is the dental insurance plan?").text
    # Only partly in the documents: the missing part is named.
    partly = ask("What dental benefits do employees get?")
    assert partly.text.endswith('Words of the question that are not in the quoted text: "dental".')


def test_other_organization_finds_none_of_it(ask, tenants) -> None:
    for question, _, _ in QUESTIONS:
        result = ask(question, user=tenants.bob, org=tenants.org_b)
        assert {name for name, _ in result.found} <= {"other.txt"}
        assert "Larkfield" not in result.text
        assert "Helios" not in result.text
