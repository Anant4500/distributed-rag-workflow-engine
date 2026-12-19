"""The numbers of the retrieval evaluation. Pure functions: no database, no model.

`hits` describes one question: for each returned chunk, best first, the set of evidence items
(by position) that this chunk contains. An empty set means that the chunk is not relevant.
"""

import math
from collections.abc import Sequence

Hits = Sequence[set[int]]


def recall(hits: Hits, evidence_count: int, k: int) -> float:
    """Share of the evidence that is in the first k chunks.

    Counted per evidence item, not per chunk: neighbouring chunks overlap, so the same sentence
    can be in two of them, and finding it once is enough.
    """
    return len(set().union(*hits[:k])) / evidence_count


def precision(hits: Hits, k: int) -> float:
    """Share of the first k places that hold a relevant chunk. An empty place is not relevant."""
    return sum(bool(found) for found in hits[:k]) / k


def reciprocal_rank(hits: Hits, k: int) -> float:
    """1 if the first relevant chunk is first, 1/2 if it is second, and so on; 0 if none is."""
    return next((1 / rank for rank, found in enumerate(hits[:k], 1) if found), 0.0)


def percentile(values: Sequence[float], percent: float) -> float:
    """Nearest-rank percentile: always a value that was really measured."""
    ordered = sorted(values)
    return ordered[max(math.ceil(percent / 100 * len(ordered)), 1) - 1]


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None
