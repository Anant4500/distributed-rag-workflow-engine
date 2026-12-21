"""Measures when the answer cache would treat two questions as the same one (see ADR 0010).

    uv run python -m scripts.eval.match            the tune half, with several limits
    uv run python -m scripts.eval.match --final    the final half, with the app's own limit only

Uses the app's rules and its local embedding model. No database, no Redis, nothing leaves this
computer. A "wrong" match would show somebody the answer to another question.
"""

import argparse
import json
from itertools import combinations
from pathlib import Path

from app.core.config import get_settings
from app.services.answer_cache import _comparable_by_meaning, _unit, compatible, decisive_parts
from app.services.embeddings import get_embedder

PAIRS = Path(__file__).with_name("question_pairs.jsonl")
LIMITS = (0.98, 0.97, 0.96, 0.95, 0.94, 0.93, 0.92, 0.91, 0.9, 0.88, 0.85)


def load(split: str) -> list[dict]:
    pairs = map(json.loads, PAIRS.read_text(encoding="utf-8").splitlines())
    # The first final test failed, and its pairs were used to improve the rules.
    wanted = ("tune", "final-1") if split == "tune" else (split,)
    return [pair for pair in pairs if pair["split"] in wanted]


class Matcher:
    def __init__(self, questions: set[str]) -> None:
        ordered = sorted(questions)
        vectors = get_embedder().embed(ordered)
        self._known = {
            q: (_unit(v), decisive_parts(q), _comparable_by_meaning(q))
            for q, v in zip(ordered, vectors, strict=True)
        }

    def similarity(self, one: str, other: str) -> float:
        return sum(a * b for a, b in zip(self._known[one][0], self._known[other][0], strict=True))

    def allowed(self, one: str, other: str) -> bool:
        (_, parts, comparable), (_, others, also) = self._known[one], self._known[other]
        return comparable and also and compatible(parts, others)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final", action="store_true", help="the newest unseen pairs")
    parser.add_argument("--save", type=Path, help="a new JSON file for the result")
    args = parser.parse_args()
    split = "final-2" if args.final else "tune"
    pairs = load(split)
    matcher = Matcher({pair[side] for pair in pairs for side in ("first", "second")})
    rows = [
        pair
        | {
            "similarity": round(matcher.similarity(pair["first"], pair["second"]), 4),
            "rules_allow": matcher.allowed(pair["first"], pair["second"]),
        }
        for pair in pairs
    ]
    limit = get_settings().answer_cache_min_similarity
    same, different = ([r for r in rows if r["same"] is wanted] for wanted in (True, False))
    print(f"{split}: {len(same)} pairs with the same meaning, {len(different)} without")
    print("limit | right matches | wrong matches | wrong without the rules")
    totals = []
    for value in (limit,) if args.final else LIMITS:
        total = {
            "limit": value,
            "right": sum(r["rules_allow"] and r["similarity"] >= value for r in same),
            "wrong": sum(r["rules_allow"] and r["similarity"] >= value for r in different),
            "wrong_without_rules": sum(r["similarity"] >= value for r in different),
        }
        totals.append(total)
        print(*total.values(), sep=" | ")

    # Every question with every other one: most of these are different, and some look alike.
    known = {frozenset((p["first"], p["second"])) for p in pairs}
    questions = sorted({p[side] for p in pairs for side in ("first", "second")})
    others = [c for c in combinations(questions, 2) if frozenset(c) not in known]
    hits = [
        (a, b) for a, b in others if matcher.allowed(a, b) and matcher.similarity(a, b) >= limit
    ]
    print(f"\n{len(others)} other combinations, matched at {limit}: {len(hits)}")
    for a, b in hits:
        print("  ", a, "|", b)
    print(f"\nWrong or missed at {limit}:")
    for row in sorted(rows, key=lambda r: -r["similarity"]):
        matched = row["rules_allow"] and row["similarity"] >= limit
        if matched != row["same"]:
            print("  ", "MISSED" if row["same"] else "WRONG ", f"{row['similarity']:.3f}", end=" ")
            print("" if row["rules_allow"] else "(rules)", row["first"], "|", row["second"])
    if args.save:
        with args.save.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(
                {
                    "split": split,
                    "embedding_model": get_settings().embedding_model,
                    "limit": limit,
                    "totals": totals,
                    "other_combinations": len(others),
                    "other_matches": hits,
                    "pairs": rows,
                },
                file,
                indent=1,
            )


if __name__ == "__main__":
    main()
