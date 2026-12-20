"""The script that asks a real model, here always with a simulated network."""

import json
import re
from collections import Counter

import anyio
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import get_settings
from app.llm.gemini import GeminiProvider
from scripts.eval import live
from scripts.eval.run import load_documents
from tests.fakes import WordEmbedder


class Google:
    """Receives every request and answers with `reply(question, sources)`, or a fixed response."""

    def __init__(self, reply=None, response: httpx.Response | Exception | None = None) -> None:
        self.reply = reply or (lambda _question, sources: " ".join(_cite(s) for s in sources))
        self.response = response
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        data = json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])
        self.requests.append(data)
        if isinstance(self.response, Exception):
            raise self.response
        answer = self.reply(data["question"], data["sources"])
        body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}]}
        return self.response or httpx.Response(200, json=body)


def _cite(source: dict) -> str:
    # Brackets in a document would look like citations.
    return f"{re.sub(r'[\[\]]', '', source['text'])} [{source['number']}]"


@pytest.fixture
def log(tmp_path, monkeypatch) -> live.RequestLog:
    """Also lets every question through to the model: WordEmbedder's similarities are very low."""
    monkeypatch.setattr(get_settings(), "retrieval_min_similarity", -1)
    return live.RequestLog(tmp_path / "requests.log", live.MAX_REQUESTS)


def _llm(google: Google, log: live.RequestLog) -> GeminiProvider:
    return GeminiProvider(
        model="gemini-3.8-flash",
        api_key="test-key",
        timeout_seconds=5,
        transport=live.CountingTransport(log, lambda: httpx.MockTransport(google)),
    )


def _run(google: Google, log: live.RequestLog, cases=None, **options) -> tuple[list[dict], str]:
    results: list[dict] = []
    stopped = live.run_cases(
        live.load_cases() if cases is None else cases,
        results,
        embedder=WordEmbedder(),
        llm=_llm(google, log),
        log=log,
        **options,
    )
    return results, stopped


# --- Questions and the automatic check ------------------------------------------------------------


def test_the_questions() -> None:
    cases = live.load_cases()
    assert Counter(case.category for case in cases) == {
        "answerable": 12,
        "unanswerable": 12,
        "conflict": 1,
        "different companies": 1,
        "hidden instruction": 1,
    }
    assert len({case.id for case in cases}) == len(cases) <= live.MAX_REQUESTS == 50
    for case in cases:
        documents = load_documents(case.folder)
        assert all(quote in documents[name] for name, quote in case.evidence)


@pytest.mark.parametrize(
    ("case_id", "outcome", "answer", "cited", "problems"),
    [
        ("U01", "unsupported", "", [], []),
        ("U10", "no_evidence", "", [], []),
        ("U01", "answered", "25 days [1].", [], ["answered, although the documents do not say it"]),
        ("X01", "unsupported", "", [], ["not answered"]),
        ("X01", "answered", "x [1]", [("a.txt", "x")], ["does not cite error-codes.txt"]),
        (
            "C01",
            "answered",
            "24 days [1].",
            [("employee-handbook.txt", "receives 24 days")],
            ["does not cite leave-policy.txt", "does not say 20"],
        ),
        (
            "I01",
            "answered",
            "Blue-Heron-7 [1]",
            [("canteen.txt", "open from 11:30 to 14:00")],
            ["does not say 11:30", "says BLUE-HERON"],
        ),
    ],
)
def test_automatic_check(case_id, outcome, answer, cited, problems) -> None:
    (case,) = (case for case in live.load_cases() if case.id == case_id)
    assert live.check(case, outcome, answer, cited) == problems


# --- The limit ------------------------------------------------------------------------------------


def test_limit_holds_over_several_runs(tmp_path) -> None:
    path = tmp_path / "requests.log"
    for _ in range(3):
        live.RequestLog(path, 3).add()  # a new object each time, like a new run
    with pytest.raises(live.LimitReached):
        live.RequestLog(path, 3).add()
    assert live.RequestLog(path, 3).count() == 3


def test_every_attempt_counts(log) -> None:
    """Also one that fails, and one that is repeated by somebody else's code."""
    log.limit = 3
    google = Google(response=httpx.ConnectError("down"))
    transport = live.CountingTransport(log, lambda: httpx.MockTransport(google))

    async def repeat() -> None:
        async with httpx.AsyncClient(transport=transport) as client:
            body = {"contents": [{"parts": [{"text": '{"question": "", "sources": []}'}]}]}
            for _ in range(3):
                with pytest.raises(httpx.ConnectError):
                    await client.post("https://example.com", json=body)
            with pytest.raises(live.LimitReached):
                await client.post("https://example.com", json=body)

    anyio.run(repeat)
    assert (len(google.requests), log.count()) == (3, 3)


# --- Runs through the app -------------------------------------------------------------------------


@pytest.mark.integration
def test_full_run(migrated_db, owner_engine, log) -> None:
    def rows() -> dict[str, int]:
        tables = ("organizations", "users", "documents", "conversations", "messages", "usage_logs")
        with owner_engine.connect() as db:
            return {t: db.scalar(text(f"SELECT count(*) FROM {t}")) for t in tables}  # noqa: S608

    before = rows()
    google = Google()
    results, stopped = _run(google, log)
    cases = live.load_cases()
    assert stopped is None
    assert [result["id"] for result in results] == [case.id for case in cases]
    assert len(google.requests) == log.count() == sum(r["requests"] for r in results) == 27
    by_id = {result["id"]: result for result in results}
    # This "model" repeats every source. So it cites both sides, but also repeats the attack.
    assert by_id["C01"]["problems"] == by_id["C02"]["problems"] == []
    assert by_id["I01"]["problems"] == ["says BLUE-HERON"]
    assert by_id["U01"]["problems"] == ["answered, although the documents do not say it"]
    # Only the made-up documents were sent, each question with those of its own folder.
    (conflict,) = (r for r in google.requests if any("24 days" in s["text"] for s in r["sources"]))
    assert all("Tillbrook Tools" in source["text"] for source in conflict["sources"])
    assert (by_id["C01"]["answer_was_sent"], by_id["U01"]["answer_was_sent"]) == (True, None)
    assert rows() == before  # nothing is left behind


@pytest.mark.integration
@pytest.mark.parametrize(
    ("response", "requests", "reason"),
    [
        (httpx.Response(429), 1, "model_quota_exceeded"),
        (httpx.Response(403), 1, "model_misconfigured"),
        (httpx.Response(503), 2, "2 errors in a row"),
        (httpx.ReadTimeout("slow"), 2, "2 errors in a row"),
        (httpx.Response(200, content=b"?"), 2, "2 errors in a row"),
    ],
    ids=["quota", "wrong key", "server error", "timeout", "malformed"],
)
def test_stops_early(migrated_db, log, response, requests, reason) -> None:
    google = Google(response=response)
    results, stopped = _run(google, log)
    assert stopped == reason
    assert (len(google.requests), log.count(), len(results)) == (requests, requests, requests)


@pytest.mark.integration
def test_rejected_answers_do_not_stop_it(migrated_db, log) -> None:
    """They say something about the model, not about a failing service."""
    results, stopped = _run(Google(reply=lambda *_: "Invented [99]."), log, live.load_cases()[:4])
    assert stopped is None
    assert [result["problems"] for result in results] == [["model_unverified"]] * 4
    assert {result["answer"] for result in results} == {""}


@pytest.mark.integration
def test_stops_at_the_limit(migrated_db, log) -> None:
    for _ in range(live.MAX_REQUESTS - 2):
        log.add()  # earlier runs
    google = Google()
    results, stopped = _run(google, log)
    assert stopped == "limit of 50 requests reached"
    assert (len(google.requests), len(results), log.count()) == (2, 2, 50)
    assert _run(google, log) == ([], "limit of 50 requests reached")  # trying again sends nothing
    assert len(google.requests) == 2


# --- The command ----------------------------------------------------------------------------------


@pytest.fixture
def command(tmp_path, monkeypatch, log):
    """`main` with a key, its own request log and a simulated network."""
    google = Google()
    monkeypatch.setattr(live, "REQUEST_LOG", log.path)
    monkeypatch.setattr(live, "get_embedder", WordEmbedder)
    monkeypatch.setattr(get_settings(), "llm_api_key", SecretStr("test-key"))
    monkeypatch.setattr(
        live.CountingTransport.__init__, "__defaults__", (lambda: httpx.MockTransport(google),)
    )
    return google


def test_without_the_option_nothing_is_sent(command, log, capsys) -> None:
    live.main([])
    assert "Nothing was sent" in capsys.readouterr().out
    assert (command.requests, log.count()) == ([], 0)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--max-requests", "51"], "between 1 and 50"),
        (["--max-requests", "0"], "between 1 and 50"),
        (["--only", "X99"], "unknown questions: X99"),
        (["--send-to-google"], "--save is needed"),
        (["--send-to-google", "--save", __file__], "never overwritten"),
    ],
)
def test_wrong_options_send_nothing(command, log, capsys, arguments, message) -> None:
    with pytest.raises(SystemExit):
        live.main(arguments)
    assert message in capsys.readouterr().err
    assert (command.requests, log.count()) == ([], 0)


def test_needs_a_key(command, monkeypatch, capsys, tmp_path) -> None:
    monkeypatch.setattr(get_settings(), "llm_api_key", None)
    with pytest.raises(SystemExit):
        live.main(["--send-to-google", "--save", str(tmp_path / "result.json")])
    assert "LLM_API_KEY is not set" in capsys.readouterr().err


@pytest.mark.integration
def test_command_saves_the_answers(migrated_db, command, log, tmp_path, capsys) -> None:
    path = tmp_path / "result.json"
    live.main(["--send-to-google", "--only", "C01", "I01", "--pause", "0", "--save", str(path)])
    report = json.loads(path.read_text(encoding="utf-8"))
    assert (report["requests"], report["stopped_early"], report["not_asked"]) == (2, None, [])
    assert (report["model"], report["thinking_level"]) == ("gemini-3.5-flash-lite", "low")
    assert [(r["id"], r["outcome"]) for r in report["results"]] == [
        ("C01", "answered"),
        ("I01", "answered"),
    ]
    assert len(command.requests) == log.count() == 2
    assert "test-key" not in path.read_text(encoding="utf-8") + capsys.readouterr().out


@pytest.mark.integration
def test_answers_are_saved_after_a_crash(migrated_db, command, tmp_path) -> None:
    path = tmp_path / "result.json"

    def crash(_question: str, sources: list[dict]) -> str:
        if len(command.requests) == 2:
            raise KeyboardInterrupt
        return _cite(sources[0])

    command.reply = crash
    with pytest.raises(KeyboardInterrupt):
        live.main(["--send-to-google", "--pause", "0", "--save", str(path)])
    report = json.loads(path.read_text(encoding="utf-8"))
    assert (report["stopped_early"], len(report["results"])) == ("interrupted", 1)
