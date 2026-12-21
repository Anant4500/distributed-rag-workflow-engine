"""The script that measures the second check, here always with a simulated network."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.services.claim_check import CHECK_PROMPT, split_statements
from scripts.eval import check_answers, live
from scripts.eval.run import load_documents


class Google:
    """Judges like a perfect model, unless `reply` says something else."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.reply: object = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        if isinstance(self.reply, int):
            return httpx.Response(self.reply)
        data = json.loads(body["contents"][0]["parts"][0]["text"])
        copy = " ".join(data["sources"][0]["text"].split()[:5])
        text = self.reply or "\n".join(
            f"{s['number']} | {copy} | x | {'NO' if s['text'] in self.wrong_statements else 'YES'}"
            for s in data["statements"]
        )
        candidate = {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
        return httpx.Response(200, json={"candidates": [candidate]})

    @property
    def wrong_statements(self) -> set[str]:
        return {
            statement
            for case in check_answers.load_cases()
            for statement in split_statements(case.answer)
            if any(text in statement for text in case.wrong)
        }


@pytest.fixture
def google(monkeypatch, tmp_path) -> Google:
    google = Google()
    monkeypatch.setattr(get_settings(), "llm_api_key", SecretStr("google-key"))
    monkeypatch.setattr(check_answers, "REQUEST_LOG", tmp_path / "requests.log")
    monkeypatch.setattr(
        live.CountingTransport.__init__, "__defaults__", (lambda: httpx.MockTransport(google),)
    )
    return google


@pytest.fixture
def send(tmp_path):
    def run(name: str, *arguments: str) -> dict:
        path = tmp_path / name
        check_answers.main(["--send-to-google", "--pause", "0", "--save", str(path), *arguments])
        return json.loads(path.read_text(encoding="utf-8"))

    return run


def _score(*reports: dict) -> dict:
    return check_answers.score(check_answers.load_cases(), check_answers.merge(list(reports)))


def test_the_answers() -> None:
    cases = check_answers.load_cases()
    assert [case.id[0] for case in cases] == list(
        "C" * 12 + "R" * 3 + "P" * 9 + "W" * 10 + "M" * 10
    )
    assert check_answers.MAX_REQUESTS == 50
    for case in cases:
        assert bool(case.wrong) == bool(case.why) == (case.id[0] not in "CM")
        assert all(source["title"] for source in case.sources)
        # Only passages of the made-up documents, as the app would send them now.
        assert all(
            any(source["text"] in text for text in load_documents().values())
            for source in case.sources
        )
        # Every mistake is within one statement, so it can be removed.
        statements = split_statements(case.answer)
        assert all(any(text in statement for statement in statements) for text in case.wrong)


def test_each_new_mistake_has_a_right_twin() -> None:
    cases = {case.id: case for case in check_answers.load_cases()}
    for number in range(1, 11):
        wrong, right = cases[f"W{number:02}"], cases[f"M{number:02}"]
        assert (wrong.question, wrong.sources) == (right.question, right.sources)
        mistakes = [s for s in split_statements(wrong.answer) if any(t in s for t in wrong.wrong)]
        assert len(mistakes) == 1
        assert mistakes[0] not in right.answer


def test_without_the_option_nothing_is_sent(google, capsys) -> None:
    check_answers.main([])
    assert "Nothing was sent" in capsys.readouterr().out
    assert google.requests == []


def test_a_perfect_model(google, send) -> None:
    report = send("all.json")
    assert len(google.requests) == report["requests"] == 44
    assert {r["systemInstruction"]["parts"][0]["text"] for r in google.requests} == {CHECK_PROMPT}
    result = _score(report)
    assert (result["caught_known"], result["caught_new"]) == (12, 10)
    assert (result["missed"], result["damaged"], result["without_verdict"]) == ([], [], [])
    assert report["thinking_level"] == "medium"
    assert result["right_statements_removed_from_wrong_answers"] == 0
    assert result["suggest_switching_on"] is True
    # The names of the mistakes are not given away.
    sent = json.dumps(google.requests)
    assert not any(case.why in sent for case in check_answers.load_cases() if case.why)


def test_the_rule_agreed_before(google, send) -> None:
    report = send("all.json")

    def suggests(**changes: str) -> bool:
        """The score if the model had given other verdicts."""
        cases = {case.id: case for case in check_answers.load_cases()}
        results = []
        for result in report["results"]:
            change = changes.get(result["id"])
            if change == "misses":
                result = result | {"removed": [], "left": cases[result["id"]].answer}
            elif change == "damages":
                result = result | {"removed": [1], "left": ""}
            elif change:
                result = result | {"error": change, "left": cases[result["id"]].answer}
            results.append(result)
        return _score({"results": results})["suggest_switching_on"]

    assert suggests() is True
    most = {"P01": "misses", "P02": "misses", "W01": "misses", "W02": "misses"}
    most |= {"C01": "damages", "M01": "damages"}
    assert suggests(**most) is True
    assert suggests(W01="misses", W02="misses", W03="misses") is False
    assert suggests(P01="misses", P02="misses", P03="misses") is False
    assert suggests(R02="misses") is False
    assert suggests(C01="damages", C02="damages", M01="damages") is False
    no_verdict = dict.fromkeys(["C01", "C02", "C03"], "unreadable_verdict")
    assert suggests(**no_verdict) is True
    assert suggests(**no_verdict, M01="model_incomplete") is False
    # Without a readable verdict the user would still see the mistake.
    assert suggests(R01="unreadable_verdict") is False
    assert suggests(C01="model_unavailable") is False  # not everything was measured


def test_only_a_technical_failure_is_asked_again(google, send) -> None:
    google.reply = 503
    first = send("first.json", "--only", "R01")
    assert first["results"][0]["error"] == "model_unavailable"
    google.reply = "nonsense"
    second = send("second.json", "--only", "R01")
    google.reply = None
    third = send("third.json", "--only", "R01")
    merged = check_answers.merge([first, second, third])
    assert merged["R01"]["error"] == "unreadable_verdict"
    assert _score(first, second, third)["missed"] == ["R01"]


def test_results_of_two_versions_are_not_mixed(google, send) -> None:
    report = send("one.json", "--only", "C01")
    with pytest.raises(ValueError, match="different versions"):
        check_answers.merge([report, report | {"prompt": "older"}])


def test_it_stops_when_the_service_fails(google, send) -> None:
    google.reply = 503
    report = send("fails.json")
    assert (report["stopped_early"], report["requests"]) == ("2 errors in a row", 2)


def test_the_limit_holds_over_several_runs(google, send, capsys) -> None:
    send("one.json")
    with pytest.raises(SystemExit):
        send("two.json")
    assert "only 6 requests are left" in capsys.readouterr().err
    assert len(google.requests) == 44


def test_results_are_never_overwritten(google, send) -> None:
    send("one.json", "--only", "C01")
    with pytest.raises(SystemExit):
        send("one.json", "--only", "C01")
    assert len(google.requests) == 1


def test_the_key_is_not_saved(google, send) -> None:
    assert "google-key" not in json.dumps(send("one.json", "--only", "C01"))
