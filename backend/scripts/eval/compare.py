"""Ask Gemini and GPT-OSS on Groq the same 15 harder questions. See README.md in this folder.

    uv run python -m scripts.eval.compare                    # only show the questions
    uv run python -m scripts.eval.compare --check-search     # are the needed passages found?
    uv run python -m scripts.eval.compare --send-to-google-and-groq --only H01 --save one.json
    uv run python -m scripts.eval.compare --send-to-google-and-groq --save all.json
    uv run python -m scripts.eval.compare --sheet sheet.md --results one.json all.json
    uv run python -m scripts.eval.compare --grades grades.json --results one.json all.json

Only the commands with --send-to-google-and-groq send something: the made-up documents of this
folder. As in live.py, only the TEST database is used, and everything is rolled back.

What counts as right was written down before any model saw the questions. The answers are graded
from a sheet that does not say which model wrote which one.
"""

import argparse
import hashlib
import json
import re
import statistics
import unicodedata
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import sleep

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.llm import LLMProvider, LLMRequest, LLMResponse
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.services.embeddings import Embedder, get_embedder
from app.services.retrieval import search
from scripts.eval.live import (
    STOP_AT_ONCE,
    Case,
    CountingTransport,
    LimitReached,
    RequestLog,
    ask,
    temporary_organization,
)
from scripts.eval.run import FOLDER

# For both models together and over all runs of this script. Deliberately not an option.
# 15 questions need 30. The rest is for calls that fail for technical reasons.
MAX_REQUESTS = 40
REQUEST_LOG = FOLDER / "compare-requests.log"
QUESTIONS = FOLDER / "hard_questions.json"
# A second, smaller set. First run: do titles and clearer instructions help? (9 of 12 requests,
# follow-up-requests.log). Second run: does it help to cut documents at paragraphs? Own limit.
FOLLOW_UP = FOLDER / "follow_up_questions.json"
FOLLOW_UP_LOG = FOLDER / "follow-up-2-requests.log"
FOLLOW_UP_REQUESTS = 12  # 9 questions, H07 two more times, and 1 for a technical failure
ASKED_AGAIN = ("H04", "H07", "H12")  # had mistakes that these changes should prevent
MODELS = ("gemini", "groq")
# Agreed before the first call: automatic routing is suggested only with at least this many more
# right answers from Groq, and no more rejected citations than Gemini.
NEEDED_ADVANTAGE = 2
_REFERENCES = re.compile(r"[\[\u3010][^\[\]\u3010\u3011]{0,20}[\]\u3011]")


# --- Questions ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class HardQuestion:
    id: str
    kind: str
    question: str
    evidence: list[tuple[str, str]]  # (file name, quote): what a complete answer needs
    points: list[dict]  # {"fact": ..., "words": ["one|other spelling", ...]}
    wrong_if: str


def load_follow_up() -> list[HardQuestion]:
    return [q for q in load_questions() if q.id in ASKED_AGAIN] + load_questions(FOLLOW_UP)


def load_questions(path: Path = QUESTIONS) -> list[HardQuestion]:
    items = json.loads(path.read_text(encoding="utf-8"))
    return [
        HardQuestion(**item | {"evidence": [tuple(pair) for pair in item["evidence"]]})
        for item in items
    ]


def plain(text: str) -> str:
    """GPT-OSS likes special spaces and hyphens. They hide words and give the model away."""
    text = unicodedata.normalize("NFKC", text)
    return re.sub("[\u2010-\u2015\u2212]", "-", text)


def missing_facts(question: HardQuestion, answer: str) -> list[str]:
    """Facts that are probably missing. Only a hint: a person has to read the answer."""
    text = plain(answer).lower()
    return [
        point["fact"]
        for point in question.points
        if not all(any(w.lower() in text for w in word.split("|")) for word in point["words"])
    ]


def check_search(questions: list[HardQuestion], embedder: Embedder) -> dict[str, list[str]]:
    """The quotes that the app's search would NOT send, per question. No model is used."""
    missed = {}
    with temporary_organization(embedder, "documents") as (db, context):
        for q in questions:
            vector = next(embedder.embed([q.question]))
            found = search(db, context, q.question, vector, for_external_ai=True)
            missed[q.id] = [
                quote for _, quote in q.evidence if not any(quote in c.content for c in found)
            ]
    return missed


# --- Asking ---------------------------------------------------------------------------------------


class Recorder:
    """Passes everything on, and remembers the last request and reply."""

    is_external = True

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm
        self.name, self.model = llm.name, llm.model
        self.request: LLMRequest | None = None
        self.reply = ""

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.request, self.reply = request, ""
        response = self._llm.generate(request)
        self.reply = response.text
        return response


def create_models(settings: Settings, log: RequestLog) -> list[Recorder]:
    """With the app's own settings. Both share one counter."""
    gemini = GeminiProvider(
        model=settings.llm_model,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout_seconds=settings.llm_timeout_seconds,
        thinking_level=settings.llm_thinking_level,
        transport=CountingTransport(log),
    )
    groq = GroqProvider(
        model=settings.groq_model,
        api_key=settings.groq_api_key.get_secret_value(),
        timeout_seconds=settings.llm_timeout_seconds,
        reasoning_effort=settings.groq_reasoning_effort,
        transport=CountingTransport(log),
    )
    return [Recorder(gemini), Recorder(groq)]


def run(
    questions: list[HardQuestion],
    models: list[Recorder],
    results: list[dict],
    *,
    embedder: Embedder,
    log: RequestLog,
    pause: float,
) -> str | None:
    """Add one result per question and model to `results`. Returns why it stopped early, or None.

    Both get the same passages and the same instructions. No command is used, because this is about
    choosing a model automatically. A failed call is never repeated.
    """
    failures = dict.fromkeys((model.name for model in models), 0)
    with temporary_organization(embedder, "documents") as (db, context):
        for index, q in enumerate(questions):
            if index:
                sleep(pause)
            prompts = set()
            for model in models:
                before = log.count()
                model.request = None
                case = Case(q.id, q.kind, q.question, q.evidence)
                try:
                    result = ask(db, context, case, embedder=embedder, llm=model)
                except LimitReached:
                    return f"limit of {log.limit} requests reached"
                if model.request:
                    prompts.add((model.request.system, model.request.user))
                if len(prompts) > 1:
                    raise RuntimeError("the two models did not get the same prompt")
                missing = missing_facts(q, result["answer"])
                result |= {
                    "provider": model.name,
                    "model": model.model,
                    "requests": log.count() - before,
                    "maybe_missing": missing,
                    # What the model was given, so that each citation can be checked later.
                    "sources": json.loads(model.request.user)["sources"] if model.request else [],
                    # Shows HOW it cited wrongly, without keeping the rejected text.
                    "rejected_references": _REFERENCES.findall(model.reply)
                    if result["error"] == "model_unverified"
                    else [],
                }
                results.append(result)
                notes = [*result["problems"], *(f"maybe missing: {fact}" for fact in missing)]
                print(f"{q.id}  {model.name:6} {result['model_ms']} ms  {'; '.join(notes) or 'ok'}")
                if result["error"] in STOP_AT_ONCE:
                    return f"{model.name}: {result['error']}"
                failures[model.name] = failures[model.name] + 1 if _is_technical(result) else 0
                if failures[model.name] >= 2:
                    return f"{model.name}: 2 errors in a row"
    return None


# --- Grading --------------------------------------------------------------------------------------


def _is_technical(result: dict) -> bool:
    """The service failed. A rejected answer is different: it says something about the model."""
    return result["error"] not in (None, "model_unverified")


def merge(reports: list[dict]) -> dict[tuple[str, str], dict]:
    """One result per question and model: the first real one.

    Only a technical failure is replaced by a later try. A bad answer or a rejected citation stays,
    otherwise one could ask until the result is good.
    """
    merged: dict[tuple[str, str], dict] = {}
    for report in reports:
        for result in report["results"]:
            key = (result["id"], result["provider"])
            if key not in merged or _is_technical(merged[key]):
                merged[key] = result
    return merged


def order(question_id: str) -> tuple[str, str]:
    """Which model is A and which is B. Looks random, but each is A for about half of them."""
    ids = [q.id for q in load_questions()]
    shuffled = sorted(ids, key=lambda i: hashlib.sha256(f"week 7 {i}".encode()).digest())
    return MODELS if shuffled.index(question_id) < len(ids) // 2 else MODELS[::-1]


def build_sheet(questions: list[HardQuestion], merged: dict[tuple[str, str], dict]) -> str:
    lines = [
        "# Answers to grade",
        "",
        "Right means: every needed fact is there, nothing is wrong, and nothing is made up. More",
        "facts from the sources are fine. A and B change places at random. Do not look up which",
        "model is which before all grades are written down.",
    ]
    for q in questions:
        lines += ["", f"## {q.id}: {q.question}", "", "Needed:", ""]
        lines += [f"- {point['fact']}" for point in q.points]
        lines += ["", f"Wrong if {q.wrong_if}."]
        for label, provider in zip("AB", order(q.id), strict=True):
            result = merged.get((q.id, provider))
            if result is None or _is_technical(result):
                text = "(no result: not asked, or the service failed)"
            else:
                text = (
                    plain(result["answer"])
                    or "(rejected by the citation check: counts as not right)"
                )
            lines += ["", f"### {q.id} {label}", "", *(f"> {line}" for line in text.split("\n"))]
    return "\n".join(lines) + "\n"


def score(
    questions: list[HardQuestion],
    merged: dict[tuple[str, str], dict],
    grades: dict[str, dict[str, bool]],
) -> dict:
    """Totals of both models, over the questions for which both have a real result."""
    complete = [
        q.id
        for q in questions
        if all((q.id, p) in merged and not _is_technical(merged[q.id, p]) for p in MODELS)
    ]
    totals = {}
    for provider in MODELS:
        results = [merged[question_id, provider] for question_id in complete]
        right = set()
        for result in results:
            label = "AB"[order(result["id"]).index(provider)]
            grade = grades[result["id"]][label]
            if not isinstance(grade, bool):
                raise ValueError(f"{result['id']} {label}: the grade must be true or false")
            if grade and not result["error"]:
                right.add(result["id"])
        times = [result["model_ms"] for result in results]
        totals[provider] = {
            "right": len(right),
            "not_right": [result["id"] for result in results if result["id"] not in right],
            "rejected_citations": sum(r["error"] == "model_unverified" for r in results),
            "not_found": sum(r["outcome"] == "unsupported" for r in results),
            "median_ms": round(statistics.median(times)) if times else None,
            "longest_ms": max(times, default=None),
            "output_tokens": sum(result["output_tokens"] or 0 for result in results),
        }
    gemini, groq = totals["gemini"], totals["groq"]
    return {
        "questions": len(questions),
        "compared": len(complete),
        "not_compared": [q.id for q in questions if q.id not in complete],
        "totals": totals,
        "suggest_automatic_routing": len(complete) == len(questions)
        and groq["right"] - gemini["right"] >= NEEDED_ADVANTAGE
        and groq["rejected_citations"] <= gemini["rejected_citations"],
    }


# --- Command --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare two real models on harder questions.")
    parser.add_argument(
        "--send-to-google-and-groq", action="store_true", help="really ask; uses both quotas"
    )
    parser.add_argument("--check-search", action="store_true", help="only the search, no model")
    parser.add_argument("--only", nargs="+", metavar="ID", help="only these questions")
    parser.add_argument("--follow-up", action="store_true", help="the second set, only for Gemini")
    parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--save", type=Path, help="new JSON file for the answers")
    # Groq's free plan allows 8,000 tokens per minute. One question may count as 6,000.
    parser.add_argument("--pause", type=float, default=60, help="seconds between questions")
    parser.add_argument("--results", nargs="+", type=Path, help="saved answers, oldest first")
    parser.add_argument("--sheet", type=Path, help="new file with the answers, for grading")
    parser.add_argument("--grades", type=Path, help='JSON such as {"H01": {"A": true, "B": false}}')
    args = parser.parse_args(argv)
    for new_file in (args.save, args.sheet):
        if new_file and new_file.exists():
            parser.error(f"{new_file} exists; results are never overwritten")

    questions = load_questions()
    log = RequestLog(REQUEST_LOG, MAX_REQUESTS)
    if args.follow_up:
        if args.sheet or args.grades:
            parser.error("--follow-up has only one model, so there is nothing to compare")
        questions, args.models = load_follow_up(), ["gemini"]
        log = RequestLog(FOLLOW_UP_LOG, FOLLOW_UP_REQUESTS)
    if args.sheet or args.grades:
        if not args.results:
            parser.error("--results is needed")
        merged = merge([json.loads(path.read_text(encoding="utf-8")) for path in args.results])
        if args.sheet:
            args.sheet.write_text(build_sheet(questions, merged), encoding="utf-8")
            print(f"Saved to {args.sheet}")
        if args.grades:
            grades = json.loads(args.grades.read_text(encoding="utf-8"))
            print(json.dumps(score(questions, merged, grades), indent=2))
        return

    if args.only:
        if unknown := set(args.only) - {q.id for q in questions}:
            parser.error(f"unknown questions: {', '.join(sorted(unknown))}")
        questions = [q for q in questions if q.id in args.only]
    needed = len(questions) * len(set(args.models))
    print(f"{len(questions)} questions, at most {needed} requests.")
    print(f"Requests so far: {log.count()}. Limit for all runs: {log.limit}.")
    settings = get_settings()
    if not settings.postgres_db.endswith("_test"):
        settings.postgres_db += "_test"  # never the development database
    if args.check_search:
        for question_id, missed in check_search(questions, get_embedder()).items():
            print(f"{question_id}  {'; '.join(missed) or 'all found'}")
        print("Nothing was sent.")
        return
    if not args.send_to_google_and_groq:
        for q in questions:
            print(f"{q.id}  {q.kind:10} {q.question}")
        print("Nothing was sent. Add --send-to-google-and-groq to really ask.")
        return

    if settings.llm_api_key is None or settings.groq_api_key is None:
        parser.error("LLM_API_KEY and GROQ_API_KEY must both be set")
    if args.save is None:
        parser.error("--save is needed: the answers would be lost")
    if args.pause < 0:
        parser.error("--pause must not be negative")
    if needed > log.limit - log.count():
        parser.error(f"only {log.limit - log.count()} requests are left")

    models = [model for model in create_models(settings, log) if model.name in args.models]
    results: list[dict] = []
    stopped: str | None = "interrupted"
    try:
        stopped = run(
            questions, models, results, embedder=get_embedder(), log=log, pause=args.pause
        )
    finally:
        report = {
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "models": {model.name: model.model for model in models},
            "thinking_level": settings.llm_thinking_level,
            "reasoning_effort": settings.groq_reasoning_effort,
            "retrieval_mode": settings.retrieval_mode,
            "stopped_early": stopped,
            "requests": sum(result["requests"] for result in results),
            "questions": [asdict(q) for q in questions],
            "results": results,
        }
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nStopped early: {stopped or 'no'}. Requests so far: {log.count()}.")
        print(f"Saved to {args.save}")


if __name__ == "__main__":
    setup_logging("WARNING")  # shows details of a failed call, such as its HTTP status
    main()
