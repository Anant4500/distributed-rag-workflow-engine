"""How much time does a reused answer save? (see ADR 0010)

    uv run python -m scripts.eval.reuse

Asks the evaluation questions through the app's own code: without the cache, for the first time,
once more, and in other words. The test mode answers, so nothing leaves this computer and the time
of a real model is NOT included. Uses the test database and the tests' part of Redis: do not run
the tests at the same time.
"""

import argparse
import json
import statistics
import time
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.llm.fake import FakeProvider
from app.models import UsageLog
from app.services import chat
from app.services.answer_cache import get_answer_cache
from app.services.embeddings import get_embedder
from scripts.eval.live import temporary_organization
from scripts.eval.run import load_questions, use_test_database

ROUNDS = 3
# Only to reach the comparison by meaning. How often real rewordings match: scripts.eval.match.
OTHER_WORDS = "Please tell me: "


def summarize(times: list[float]) -> dict:
    ordered = sorted(times)
    return {
        "answers": len(ordered),
        "median_ms": round(statistics.median(ordered), 1),
        "p95_ms": round(ordered[max(0, -(-len(ordered) * 95 // 100) - 1)], 1),
    }


def measure(db, context, embedder, cache, questions: list[str], rounds: int = ROUNDS) -> dict:
    """Times by what the app says that it did, and not by what we expected."""
    settings, times = get_settings(), {}

    def ask(text: str, used_cache) -> str:
        conversation = chat.create_conversation(db, context, "timing")
        db.commit()
        started = time.perf_counter()
        views = chat.ask(
            db,
            context,
            conversation.id,
            text,
            embedder=embedder,
            llm=FakeProvider(),
            settings=settings,
            cache=used_cache,
        )
        elapsed = (time.perf_counter() - started) * 1000
        result = db.scalar(select(UsageLog.cache_result).where(UsageLog.id == views[-1].message.id))
        times.setdefault(result.value if result else "off", []).append(elapsed)

    try:
        for _ in range(rounds):
            cache.clear(context.organization_id)
            for question in questions:
                ask(question, None)
                ask(question, cache)
            for question in questions:
                ask(question, cache)
                ask(OTHER_WORDS + question, cache)
    finally:
        cache.clear(context.organization_id)
    return {name: summarize(values) for name, values in sorted(times.items())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path, help="a new JSON file for the result")
    args = parser.parse_args()
    settings = get_settings()
    use_test_database(settings)
    settings.redis_url = settings.redis_url[:-1] + "3"
    settings.answer_cache = "semantic"
    embedder = get_embedder()
    next(embedder.embed(["The first call loads the model."]))
    questions = [q.question for q in load_questions() if q.evidence]
    with temporary_organization(embedder, "documents") as (db, context):
        results = measure(db, context, embedder, get_answer_cache(), questions)
    print(json.dumps(results, indent=1))
    if args.save:
        report = {
            "date": date.today().isoformat(),
            "rounds": ROUNDS,
            "different_questions": len(questions),
            "not_included": "a real model, the network, login",
            "results": results,
        }
        with args.save.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
