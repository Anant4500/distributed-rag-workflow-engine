"""The script that compares two real models, here always with a simulated network."""

import json
from collections import Counter

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import get_settings
from app.services.routing import kind_of
from scripts.eval import compare, live
from scripts.eval.run import load_documents
from tests.fakes import WordEmbedder

GOOGLE, GROQ = "generativelanguage.googleapis.com", "api.groq.com"


class Internet:
    """Both providers. `replies` holds what each one says: a text, a response or an exception."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.replies: dict[str, object] = {GOOGLE: "Fact [1].", GROQ: "Fact \u30101\u3011."}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies[request.url.host]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return httpx.Response(reply.status_code, content=reply.content)
        if request.url.host == GOOGLE:
            candidate = {"finishReason": "STOP", "content": {"parts": [{"text": reply}]}}
            return httpx.Response(200, json={"candidates": [candidate]})
        choice = {"finish_reason": "stop", "message": {"content": reply}}
        return httpx.Response(200, json={"choices": [choice]})

    @property
    def hosts(self) -> list[str]:
        return [request.url.host for request in self.requests]


@pytest.fixture
def log(tmp_path) -> live.RequestLog:
    return live.RequestLog(tmp_path / "requests.log", compare.MAX_REQUESTS)


@pytest.fixture
def internet(monkeypatch, log) -> Internet:
    """`main` with two keys, its own request log and a simulated network."""
    internet = Internet()
    settings = get_settings()
    # WordEmbedder's similarities are very low. Every question must reach the models.
    monkeypatch.setattr(settings, "retrieval_min_similarity", -1)
    monkeypatch.setattr(settings, "llm_api_key", SecretStr("google-key"))
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("groq-key"))
    monkeypatch.setattr(compare, "REQUEST_LOG", log.path)
    monkeypatch.setattr(compare, "FOLLOW_UP_LOG", log.path.with_name("follow-up.log"))
    monkeypatch.setattr(compare, "get_embedder", WordEmbedder)
    monkeypatch.setattr(
        live.CountingTransport.__init__, "__defaults__", (lambda: httpx.MockTransport(internet),)
    )
    return internet


@pytest.fixture
def send(tmp_path):
    """Run the command for real, on the simulated network. Returns the saved report."""

    def run(*arguments: str) -> dict:
        path = tmp_path / f"result-{len(list(tmp_path.iterdir()))}.json"
        compare.main(["--send-to-google-and-groq", "--pause", "0", "--save", str(path), *arguments])
        return json.loads(path.read_text(encoding="utf-8"))

    return run


# --- Questions ------------------------------------------------------------------------------------


def test_the_questions() -> None:
    questions, documents = compare.load_questions(), load_documents()
    assert Counter(q.kind for q in questions) == {
        "compare": 5,
        "summarize": 3,
        "reasoning": 5,
        "multi_part": 2,
    }
    assert len({q.id for q in questions}) == 15
    assert compare.MAX_REQUESTS == 40
    for q in questions:
        assert kind_of(q.question) == q.kind  # all of them would go to the second model
        assert all(quote in documents[name] for name, quote in q.evidence)
        assert q.points
        assert q.wrong_if


def test_the_follow_up_questions() -> None:
    questions, documents = compare.load_follow_up(), load_documents()
    assert [q.id for q in questions] == ["H04", "H07", "H12", *(f"F0{n}" for n in range(1, 7))]
    assert compare.FOLLOW_UP_REQUESTS == 12
    for q in questions:
        assert all(quote in documents[name] for name, quote in q.evidence)


def test_hints_accept_other_spellings() -> None:
    (question,) = (q for q in compare.load_questions() if q.id == "H03")
    right = "Velmar: 2% per week, up to 10% [1]. Tasko: 1 percent, up to 8 percent [2]."
    assert compare.missing_facts(question, right) == []
    assert len(compare.missing_facts(question, "Velmar: 2%, up to 10% [1].")) == 1
    assert len(compare.missing_facts(question, "")) == 2
    special = right.replace("1 percent", "1\u202fpercent").replace("8 percent", "8\u00a0percent")
    assert compare.missing_facts(question, special) == []
    assert compare.plain("HX\u2011200, 15\u202fminutes") == "HX-200, 15 minutes"


# --- Asking ---------------------------------------------------------------------------------------


def test_without_the_option_nothing_is_sent(internet, log, capsys) -> None:
    compare.main([])
    assert "Nothing was sent" in capsys.readouterr().out
    assert (internet.requests, log.count()) == ([], 0)


@pytest.mark.integration
def test_checking_the_search_sends_nothing(migrated_db, internet, log, capsys) -> None:
    compare.main(["--check-search"])
    output = capsys.readouterr().out
    assert "H15" in output
    assert "Nothing was sent" in output
    assert (internet.requests, log.count()) == ([], 0)


@pytest.mark.integration
def test_full_run(migrated_db, owner_engine, internet, log, send, capsys) -> None:
    def rows() -> dict[str, int]:
        tables = ("organizations", "users", "documents", "messages", "usage_logs")
        with owner_engine.connect() as db:
            return {t: db.scalar(text(f"SELECT count(*) FROM {t}")) for t in tables}  # noqa: S608

    before = rows()
    report = send()
    assert internet.hosts == [GOOGLE, GROQ] * 15
    assert report["stopped_early"] is None
    assert report["requests"] == log.count() == 30
    assert Counter(r["provider"] for r in report["results"]) == {"gemini": 15, "groq": 15}
    assert {r["answer"] for r in report["results"]} == {"Fact [1]."}
    assert rows() == before  # nothing is left behind
    for result in report["results"]:
        assert result["cited"][0]["number"] == result["sources"][0]["number"] == 1

    documents = "".join(load_documents().values())
    for google, groq in zip(internet.requests[::2], internet.requests[1::2], strict=True):
        google_body, groq_body = json.loads(google.content), json.loads(groq.content)
        system, user = (message["content"] for message in groq_body["messages"])
        assert google_body["contents"][0]["parts"][0]["text"] == user
        assert google_body["systemInstruction"]["parts"][0]["text"] == system
        # Only made-up documents.
        assert all(s["text"][:60] in documents for s in json.loads(user)["sources"])
        assert "groq-key" not in str(google.headers.raw)
        assert "google-key" not in str(groq.headers.raw)
    saved = json.dumps(report) + capsys.readouterr().out
    assert "google-key" not in saved
    assert "groq-key" not in saved


@pytest.mark.integration
def test_the_limit_counts_both_models_and_all_runs(migrated_db, internet, log, send) -> None:
    send()
    send("--only", "H01", "H02", "H03", "H04", "H05")
    assert log.count() == 40
    for arguments in ([], ["--only", "H01", "--models", "groq"]):
        with pytest.raises(SystemExit):
            send(*arguments)
    assert len(internet.requests) == log.count() == 40


@pytest.mark.integration
@pytest.mark.parametrize(
    ("reply", "requests", "reason"),
    [
        (httpx.Response(429), 2, "groq: model_quota_exceeded"),
        (httpx.Response(401), 2, "groq: model_misconfigured"),
        (httpx.Response(503), 4, "groq: 2 errors in a row"),
        (httpx.ReadTimeout("slow"), 4, "groq: 2 errors in a row"),
    ],
    ids=["quota", "wrong key", "server error", "timeout"],
)
def test_stops_early_and_never_repeats(
    migrated_db, internet, log, send, reply, requests, reason
) -> None:
    internet.replies[GROQ] = reply
    report = send()
    assert report["stopped_early"] == reason
    assert len(internet.requests) == log.count() == len(report["results"]) == requests


@pytest.mark.integration
def test_rejected_citations_are_recorded_without_the_answer(migrated_db, internet, send) -> None:
    internet.replies[GROQ] = "Invented claim \u30101\u2020L3-L5\u3011, and more [1]."
    report = send("--only", "H01", "H02", "H03")
    assert report["stopped_early"] is None  # this is a result, not a failing service
    rejected = [r for r in report["results"] if r["provider"] == "groq"]
    assert [r["error"] for r in rejected] == ["model_unverified"] * 3
    assert rejected[0]["rejected_references"] == ["\u30101\u2020L3-L5\u3011", "[1]"]
    assert "Invented claim" not in json.dumps(report)


@pytest.mark.integration
def test_one_model_alone(migrated_db, internet, send) -> None:
    """For a second try after a technical failure."""
    report = send("--only", "H07", "--models", "groq")
    assert internet.hosts == [GROQ]
    assert report["models"] == {"groq": "openai/gpt-oss-120b"}


@pytest.mark.integration
def test_the_follow_up_asks_only_gemini_and_has_its_own_limit(
    migrated_db, internet, log, send
) -> None:
    report = send("--follow-up")
    assert internet.hosts == [GOOGLE] * 9
    assert (report["requests"], log.count()) == (9, 0)
    send("--follow-up", "--only", "F01", "F02", "F03")
    with pytest.raises(SystemExit):
        send("--follow-up", "--only", "F01")
    assert len(internet.requests) == 12


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--follow-up", "--sheet", "new.md"], "nothing to compare"),
        (["--only", "H99"], "unknown questions: H99"),
        (["--send-to-google-and-groq"], "--save is needed"),
        (["--send-to-google-and-groq", "--save", __file__], "never overwritten"),
        (["--sheet", __file__], "never overwritten"),
        (["--sheet", "new.md"], "--results is needed"),
        (["--send-to-google-and-groq", "--save", "new.json", "--pause", "-1"], "--pause"),
    ],
)
def test_wrong_options_send_nothing(internet, log, capsys, arguments, message) -> None:
    with pytest.raises(SystemExit):
        compare.main(arguments)
    assert message in capsys.readouterr().err
    assert (internet.requests, log.count()) == ([], 0)


@pytest.mark.parametrize("missing", ["llm_api_key", "groq_api_key"])
def test_needs_both_keys(internet, monkeypatch, capsys, missing) -> None:
    monkeypatch.setattr(get_settings(), missing, None)
    with pytest.raises(SystemExit):
        compare.main(["--send-to-google-and-groq", "--save", "new.json"])
    assert "must both be set" in capsys.readouterr().err
    assert internet.requests == []


# --- Grading --------------------------------------------------------------------------------------

QUESTIONS = compare.load_questions()
IDS = [q.id for q in QUESTIONS]


def _result(question_id: str, provider: str, error: str | None = None, answer="Fact [1].") -> dict:
    return {
        "id": question_id,
        "provider": provider,
        "error": error,
        "outcome": "error" if error else "answered",
        "answer": "" if error else answer,
        "model_ms": 2000 if provider == "groq" else 1000,
        "output_tokens": 10,
    }


def _merged(**errors: dict[str, str]) -> dict:
    """Results of all questions. `errors` holds {question: error} per provider."""
    results = [_result(i, p, errors.get(p, {}).get(i)) for i in IDS for p in compare.MODELS]
    return compare.merge([{"results": results}])


def _grades(gemini_right: int, groq_right: int) -> dict:
    """The first n answers of each model are right, written down as A and B."""
    right = {"gemini": gemini_right, "groq": groq_right}
    return {
        question_id: {
            label: index < right[provider]
            for label, provider in zip("AB", compare.order(question_id), strict=True)
        }
        for index, question_id in enumerate(IDS)
    }


def test_neither_model_is_usually_first() -> None:
    first = Counter(compare.order(question_id)[0] for question_id in IDS)
    assert sorted(first.values()) == [7, 8]
    assert all(set(compare.order(question_id)) == set(compare.MODELS) for question_id in IDS)


def test_the_sheet_does_not_name_the_models() -> None:
    sheet = compare.build_sheet(QUESTIONS, _merged(groq={"H02": "model_unverified"}))
    for name in ("gemini", "groq", "gpt", "google", "2000"):
        assert name not in sheet.lower()
    assert sheet.count("> Fact [1].") == 29
    assert sheet.count("rejected by the citation check") == 1
    assert all(point["fact"] in sheet for q in QUESTIONS for point in q.points)


@pytest.mark.parametrize(
    ("gemini", "groq", "suggested"),
    [(12, 14, True), (12, 13, False), (13, 15, True), (14, 15, False), (15, 12, False)],
)
def test_two_more_right_answers_are_needed(gemini, groq, suggested) -> None:
    report = compare.score(QUESTIONS, _merged(), _grades(gemini, groq))
    totals = report["totals"]
    assert (totals["gemini"]["right"], totals["groq"]["right"]) == (gemini, groq)
    assert (totals["gemini"]["median_ms"], totals["groq"]["median_ms"]) == (1000, 2000)
    assert report["suggest_automatic_routing"] is suggested


def test_more_rejected_citations_prevent_the_suggestion() -> None:
    merged = _merged(groq={"H15": "model_unverified"})
    report = compare.score(QUESTIONS, merged, _grades(5, 15))
    assert report["totals"]["groq"]["right"] == 14  # a rejected answer is never right
    assert report["totals"]["groq"]["not_right"] == ["H15"]
    assert report["suggest_automatic_routing"] is False


def test_no_suggestion_while_a_result_is_missing() -> None:
    report = compare.score(QUESTIONS, _merged(gemini={"H03": "model_timeout"}), _grades(5, 15))
    assert (report["compared"], report["not_compared"]) == (14, ["H03"])
    assert report["totals"]["groq"]["right"] == 14  # both models over the same questions
    assert report["suggest_automatic_routing"] is False


def test_only_technical_failures_can_be_replaced() -> None:
    def merged(first: dict, second: dict) -> dict:
        return compare.merge([{"results": [first]}, {"results": [second]}])["H01", "groq"]

    good = _result("H01", "groq", answer="Better [1].")
    assert merged(_result("H01", "groq", "model_timeout"), good) == good
    for first in (_result("H01", "groq"), _result("H01", "groq", "model_unverified")):
        assert merged(first, good) == first


@pytest.mark.integration
def test_from_the_answers_to_the_total(migrated_db, internet, send, tmp_path, capsys) -> None:
    send()
    results = str(next(tmp_path.glob("result-*.json")))
    sheet, grades = tmp_path / "sheet.md", tmp_path / "grades.json"
    compare.main(["--sheet", str(sheet), "--results", results])
    assert "### H15 B" in sheet.read_text(encoding="utf-8")
    grades.write_text(json.dumps(_grades(10, 12)), encoding="utf-8")
    capsys.readouterr()
    compare.main(["--grades", str(grades), "--results", results])
    report = json.loads(capsys.readouterr().out)
    assert report["compared"] == 15
    assert report["suggest_automatic_routing"] is True
