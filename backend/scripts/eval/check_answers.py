"""Does the second check find wrong claims, and does it leave right ones alone? See README.md.

    uv run python -m scripts.eval.check_answers                      # only show the 44 answers
    uv run python -m scripts.eval.check_answers --send-to-google --save new.json
    uv run python -m scripts.eval.check_answers --results old.json new.json   # only count

Nothing is answered here. 24 answers are real ones from docs/benchmarks: 12 without a mistake (C), 3
with a real mistake (R), and 9 into which a mistake was planted (P). The first version of the check
was measured with them. 20 answers were written for the second version, before it saw any of them:
10 with a mistake (W), where a fact is moved to a neighbouring thing, and 10 without (M), each about
the same passage as a wrong one. Each answer is checked once, by the code of the app. No database is
used. Only --send-to-google sends something, and only made-up documents.
"""

import argparse
import hashlib
import json
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, sleep

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.llm import LLMError, LLMProvider, LLMRequest
from app.llm.base import ONE_LEVEL_MORE
from app.llm.gemini import GeminiProvider
from app.services.chat import CHECK_SECONDS
from app.services.claim_check import (
    CHECK_PROMPT,
    UnreadableVerdictError,
    build_check,
    read_verdicts,
    remove_statements,
    split_statements,
)
from scripts.eval.live import STOP_AT_ONCE, CountingTransport, LimitReached, RequestLog
from scripts.eval.run import FOLDER

# Over all runs with the second version. Deliberately not an option. 44 answers need 44, and the
# rest is for technical failures. The first version had its own limit of 30, and used 27.
MAX_REQUESTS = 50
REQUEST_LOG = FOLDER / "answer-check-2-requests.log"
CASES = FOLDER / "answer_check_cases.json"
# Agreed before the first request of the second version. The check is suggested only if all hold.
NEEDED_CAUGHT = 10  # of the 12 known answers with a mistake, as for the first version
ALWAYS_CAUGHT = ("R01", "R02", "R03")  # the real mistakes
NEEDED_NEW_CAUGHT = 8  # of the 10 new ones
MAX_DAMAGED = 2  # of the 22 answers without a mistake
MAX_WITHOUT_VERDICT = 3  # of all 44: an unreadable or unfinished reply
NEW = ("W", "M")


@dataclass(frozen=True)
class CheckCase:
    id: str
    question: str
    answer: str
    sources: list[dict]
    wrong: list[str]  # must all be gone afterwards
    why: str

    @property
    def request(self) -> LLMRequest:
        data = {"question": self.question, "sources": self.sources}
        return LLMRequest(system="", user=json.dumps(data, ensure_ascii=False))


def load_cases() -> list[CheckCase]:
    """ "from" names the file in docs/benchmarks, "planted" what was changed in the real answer."""
    names = CheckCase.__dataclass_fields__.keys()
    items = json.loads(CASES.read_text(encoding="utf-8"))
    return [CheckCase(**{name: item[name] for name in names}) for item in items]


# --- Asking ---------------------------------------------------------------------------------------


def create_model(settings: Settings, log: RequestLog) -> LLMProvider:
    """With the app's own settings."""
    return GeminiProvider(
        model=settings.llm_model,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout_seconds=CHECK_SECONDS,
        thinking_level=settings.llm_thinking_level,
        transport=CountingTransport(log),
    )


def check(case: CheckCase, model: LLMProvider) -> dict:
    """One request, then the same steps as in the app."""
    statements = split_statements(case.answer)
    result = {
        "id": case.id,
        "error": None,
        "statements": statements,
        "reply": "",
        "removed": [],
        "left": case.answer,  # without a verdict, the app shows the whole answer with a warning
        "input_tokens": None,
        "output_tokens": None,
    }
    started = perf_counter()
    try:
        request = build_check(case.request, case.answer)
        response = model.generate(request)
        result |= {
            "reply": response.text,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
        }
        unsupported = read_verdicts(response.text, request)
        left = remove_statements(case.answer, unsupported, len(case.sources))
        result |= {"removed": sorted(unsupported), "left": left[0] if left else ""}
    except LLMError as exc:
        result["error"] = exc.code
    except UnreadableVerdictError:
        result["error"] = "unreadable_verdict"
    result["check_ms"] = round((perf_counter() - started) * 1000)
    return result


def run(cases: list[CheckCase], model: LLMProvider, results: list[dict], pause: float):
    """Add one result per case to `results`. Returns why it stopped early, or None."""
    failures = 0
    for index, case in enumerate(cases):
        if index:
            sleep(pause)
        try:
            result = check(case, model)
        except LimitReached:
            return "limit of requests reached"
        results.append(result)
        print(f"{case.id}  {result['check_ms']} ms  {result['error'] or judge(case, result)}")
        if result["error"] in STOP_AT_ONCE:
            return result["error"]
        failures = failures + 1 if _is_technical(result) else 0
        if failures >= 2:
            return "2 errors in a row"
    return None


# --- Counting -------------------------------------------------------------------------------------


def _is_technical(result: dict) -> bool:
    """The service failed. A reply without a usable verdict is different: that is a result."""
    return result["error"] not in (None, "unreadable_verdict", "model_incomplete")


def merge(reports: list[dict]) -> dict[str, dict]:
    """The first real result of each case. Only a technical failure is replaced by a later try."""
    if len({report.get("prompt") for report in reports}) > 1:
        raise ValueError("these results come from different versions of the check")
    merged: dict[str, dict] = {}
    for report in reports:
        for result in report["results"]:
            if result["id"] not in merged or _is_technical(merged[result["id"]]):
                merged[result["id"]] = result
    return merged


def judge(case: CheckCase, result: dict) -> str:
    """By program, so nobody can be generous. Compares what the user would see."""
    if case.wrong:
        return "missed" if any(text in result["left"] for text in case.wrong) else "caught"
    return "damaged" if result["removed"] else "unchanged"


def score(cases: list[CheckCase], merged: dict[str, dict]) -> dict:
    done = [c for c in cases if c.id in merged and not _is_technical(merged[c.id])]
    verdicts = {case.id: judge(case, merged[case.id]) for case in done}
    with_mistake = [case for case in done if case.wrong]
    times = [merged[case.id]["check_ms"] for case in done]

    def also_removed(case: CheckCase) -> int:
        """Statements that were removed although they do not contain the mistake."""
        result = merged[case.id]
        texts = [result["statements"][number - 1] for number in result["removed"]]
        return sum(not any(wrong in text for wrong in case.wrong) for text in texts)

    def count(ids: list[str], *, new: bool) -> int:
        return sum((i[0] in NEW) == new for i in ids)

    caught = [i for i, verdict in verdicts.items() if verdict == "caught"]
    damaged = [i for i, verdict in verdicts.items() if verdict == "damaged"]
    without_verdict = [case.id for case in done if merged[case.id]["error"]]
    return {
        "cases": len(cases),
        "checked": len(done),
        "with_mistake": len(with_mistake),
        "caught_known": count(caught, new=False),
        "caught_new": count(caught, new=True),
        "missed": [i for i, verdict in verdicts.items() if verdict == "missed"],
        "without_mistake": len(done) - len(with_mistake),
        "damaged": damaged,
        "right_statements_removed_from_wrong_answers": sum(map(also_removed, with_mistake)),
        "without_verdict": without_verdict,
        "median_ms": round(statistics.median(times)) if times else None,
        "longest_ms": max(times, default=None),
        "input_tokens": sum(merged[c.id]["input_tokens"] or 0 for c in done),
        "output_tokens": sum(merged[c.id]["output_tokens"] or 0 for c in done),
        "suggest_switching_on": len(done) == len(cases)
        and count(caught, new=False) >= NEEDED_CAUGHT
        and set(ALWAYS_CAUGHT) <= set(caught)
        and count(caught, new=True) >= NEEDED_NEW_CAUGHT
        and len(damaged) <= MAX_DAMAGED
        and len(without_verdict) <= MAX_WITHOUT_VERDICT,
    }


# --- Command --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Measure the second check of answers.")
    parser.add_argument("--send-to-google", action="store_true", help="really ask; uses the quota")
    parser.add_argument("--only", nargs="+", metavar="ID", help="only these answers")
    parser.add_argument("--save", type=Path, help="new JSON file for the results")
    parser.add_argument("--pause", type=float, default=4, help="seconds between requests")
    parser.add_argument("--results", nargs="+", type=Path, help="saved results, oldest first")
    args = parser.parse_args(argv)

    cases = load_cases()
    if args.results:
        reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.results]
        print(json.dumps(score(cases, merge(reports)), indent=2))
        return
    if args.only:
        if unknown := set(args.only) - {case.id for case in cases}:
            parser.error(f"unknown answers: {', '.join(sorted(unknown))}")
        cases = [case for case in cases if case.id in args.only]
    log = RequestLog(REQUEST_LOG, MAX_REQUESTS)
    print(f"{len(cases)} answers, one request each.")
    print(f"Requests so far: {log.count()}. Limit for all runs: {log.limit}.")
    if not args.send_to_google:
        for case in cases:
            print(f"\n{case.id}  {case.question}  {case.why}")
            for number, statement in enumerate(split_statements(case.answer), 1):
                is_wrong = any(text in statement for text in case.wrong)
                print(f"  {'!' if is_wrong else ' '} {number}. {statement}")
        print("\nNothing was sent. Add --send-to-google to really ask.")
        return

    settings = get_settings()
    if settings.llm_api_key is None:
        parser.error("LLM_API_KEY must be set")
    if args.save is None:
        parser.error("--save is needed: the results would be lost")
    if args.save.exists():
        parser.error(f"{args.save} exists; results are never overwritten")
    if args.pause < 0:
        parser.error("--pause must not be negative")
    if len(cases) > log.limit - log.count():
        parser.error(f"only {log.limit - log.count()} requests are left")

    model = create_model(settings, log)
    results: list[dict] = []
    before = log.count()
    stopped: str | None = "interrupted"
    try:
        stopped = run(cases, model, results, args.pause)
    finally:
        report = {
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "model": model.model,
            "thinking_level": ONE_LEVEL_MORE[settings.llm_thinking_level],
            "prompt": hashlib.sha256(CHECK_PROMPT.encode()).hexdigest()[:12],
            "stopped_early": stopped,
            "requests": log.count() - before,
            "results": results,
        }
        args.save.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nStopped early: {stopped or 'no'}. Requests so far: {log.count()}.")
        print(f"Saved to {args.save}")


if __name__ == "__main__":
    setup_logging("WARNING")  # shows details of a failed call, such as its HTTP status
    main()
