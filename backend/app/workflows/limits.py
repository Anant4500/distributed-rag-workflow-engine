from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    """How much one run may do. Fixed here and not settings, so nobody can switch them off."""

    # About 100 pages. A longer document is refused before the start: a summary of only its first
    # part would look complete, although it is not.
    characters: int = 300_000
    # Up to this size, a model gets everything at once (about 15,000 tokens). Longer documents are
    # read in parts, and the result is written from the notes about them.
    part_characters: int = 60_000
    # A citation has at most three digits, because [2030] is a year (see grounding.check_answer).
    passages: int = 900
    searches: int = 5  # for a report, including the search for the topic itself
    report_passages: int = 20

    steps: int = 20
    requests: int = 8  # to the AI model
    tokens: int = 200_000  # sent and received, added up over all requests
    seconds: float = 600


LIMITS = Limits()
