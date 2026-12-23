"""Stand-in for a real model: free, instant, offline and predictable.

Used by all automated tests, and as the default so the app works without an API key.

It only quotes. Every source with most of the question's words is quoted, so if two documents
disagree, both are shown. From each, it takes the part with the most of these words, and always
completely: a whole paragraph, or everything below a title. It cannot tell whether a quote answers
the question, so it names the words that are missing.

The workflows get quotes as well: the beginning of some passages, spread over the document. For a
report, the parts of the topic are the searches, and the closest passages are quoted.
"""

import json
import re

from app.llm.base import LLMRequest, LLMResponse

MAX_QUOTES = 4
MAX_TITLE = 100
MAX_QUOTE = 400  # characters, only for workflows
TEST_MODE = "(Test mode: no AI model is connected, so this is a quote and not an answer.)"
TEST_MODE_WORKFLOW = (
    "(Test mode: no AI model is connected, so these are only quotes from the text.)"
)
MIN_REPEATED = 20
# Words that say nothing about the topic. A "policy" is a kind of text: the topic is "leave".
IGNORED = frozenset(
    re.findall(
        r"\w+",
        "a about an and are as at be been between by can compare could describe did difference "
        "do does each every exist exists explain for from get give had has have how i in is it "
        "its list many me much my of on or our per policies policy say should show tell that "
        "the their there these they this to us was we were what when where which who whose why "
        "will with would you your",
    )
)
SAME = {"annual": "year", "annually": "year", "yearly": "year"}

# Brackets without a letter, next to a number, or starting with "source".
_LIKE_CITATION = re.compile(
    r"[\[\u3010](?:[^\w\[\]\u3010\u3011]|[\d_])*[\]\u3011]"
    r"|[\[\u3010]\s*(?:\d|source)|\d\s*[\]\u3011]",
    re.IGNORECASE,
)


class FakeProvider:
    name = "fake"
    model = "fake"
    is_external = False

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Quote the best parts of the sources instead of reasoning about them."""
        data = json.loads(request.user)
        if request.task == "plan":
            return LLMResponse("\n".join(re.split(r",|\band\b", data["topic"])))
        if request.task == "report":
            wanted = set(_words(data["topic"]))
            closest = _without_repeats(data["sources"])[:MAX_QUOTES]
            quotes = [_choose(wanted, [source])[0][0] for source in closest]
            parts = [f"{_as_text(quote)}\n\n[{number}]" for number, quote in quotes]
            return LLMResponse("\n\n".join([TEST_MODE_WORKFLOW, *parts]))
        if request.task != "answer":
            with_headings = request.task == "compare"
            return LLMResponse(_quote_documents(data["documents"], with_headings))
        asked = _words(data["question"])
        fits, quotes = _best_quotes(set(asked), data["sources"])
        intro = (
            "The text that fits best:"
            if fits
            else "No passage clearly matches the words of the question. The closest one, which may "
            "not answer it, says:"
        )
        parts = [f"{_without_citations(quote)}\n\n[{number}]" for number, quote in quotes]
        present = _words("\n".join(quote for _, quote in quotes))
        if missing := [f'"{word}"' for base, word in asked.items() if base not in present]:
            parts.append(
                f"Words of the question that are not in the quoted text: {', '.join(missing)}."
            )
        return LLMResponse("\n\n".join([f"{TEST_MODE} {intro}", *parts]))


def _quote_documents(documents: list[dict], with_headings: bool) -> str:
    """For workflows: a few quotes from each document. From notes, the quotes are repeated."""
    parts = []
    for document in documents:
        if with_headings:
            parts.append(f"# {document['name']}")
        parts.append(TEST_MODE_WORKFLOW)
        if "notes" in document:
            parts += [quote for note in document["notes"] for quote in _quotes_in(note)[:1]]
        else:
            parts += [_beginning(source) for source in _spread(document["sources"], MAX_QUOTES)]
    return "\n\n".join(parts)


def _spread(items: list, count: int) -> list:
    """The first, the last, and others with equal distances between them."""
    if len(items) <= count:
        return items
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def _beginning(source: dict) -> str:
    paragraphs = [p.strip("\n") for p in re.split(r"\n{2,}", source["text"]) if p.strip()]
    quote = _as_text(_quote(paragraphs, 0))
    if len(quote) > MAX_QUOTE:
        quote = quote[:MAX_QUOTE].rsplit(maxsplit=1)[0] + " ..."
    return f"{quote}\n\n[{source['number']}]"


def _as_text(quote: str) -> str:
    """A line that starts with "#", as in program code, would look like a heading of the result."""
    return re.sub(r"^#", " #", _without_citations(quote), flags=re.MULTILINE)


def _quotes_in(note: str) -> list[str]:
    text = note.removeprefix(TEST_MODE_WORKFLOW).strip()
    return [quote.strip() for quote in re.findall(r".+?\n\n\[\d+\]", text, re.DOTALL)]


def _best_quotes(wanted: set[str], sources: list[dict]) -> tuple[bool, list[tuple[int, str]]]:
    """Whether the quotes fit the question, and the quotes with their source numbers."""
    texts = _without_repeats(sources)
    good = []
    for source in texts:
        # One source after the other: each has its say, even if it adds no new word.
        quotes, _ = _choose(wanted, [source])
        most = max(len(wanted & _words(quote).keys()) for _, quote in quotes)
        if most * 2 > len(wanted):
            good.append((most, quotes))
    if good:
        best = sorted(good, key=lambda item: -item[0])[:MAX_QUOTES]
        return True, [quote for item in good if item in best for quote in item[1]]
    # Maybe the question asks about two things, and each source knows one of them.
    quotes, covered = _choose(wanted, texts)
    if len(covered) * 2 > len(wanted):
        return True, quotes
    # One common word, such as "days", proves nothing. Trust the search instead: it also finds
    # other words for the same thing, and its first result is the closest.
    return False, _choose(wanted, texts[:1])[0]


def _without_repeats(sources: list[dict]) -> list[tuple[int, str]]:
    """Neighbouring passages overlap, and the same file can exist twice. Keep each text once."""
    texts: list[tuple[int, str]] = []
    everything = {source["text"] for source in sources}
    seen = set()
    for source in sources:
        text = source["text"]
        if text in seen:
            continue
        seen.add(text)
        for size in range(len(text), MIN_REPEATED - 1, -1):
            if any(other != text and other.endswith(text[:size]) for other in everything):
                text = re.sub(r"^ ?\n*", "", text[size:])
                break
        if text:
            texts.append((source["number"], text))
    return texts


def _choose(
    wanted: set[str], texts: list[tuple[int, str]]
) -> tuple[list[tuple[int, str]], set[str]]:
    """Quote the paragraph with the most wanted words. The closest source wins if several are equal.

    Another equally good one is quoted only if it adds a word, as when a question asks about two
    things. Returns the quotes and the words found in them.
    """
    candidates = []
    for number, text in texts:
        paragraphs = [p.strip("\n") for p in re.split(r"\n{2,}", text) if p.strip()]
        for index, paragraph in enumerate(paragraphs):
            candidates.append((number, paragraphs, index, wanted & _words(paragraph).keys()))
    most = max(len(found) for *_, found in candidates)

    quotes: list[tuple[int, str]] = []
    covered: set[str] = set()
    for number, paragraphs, index, found in candidates:
        if len(found) == most and (not quotes or found - covered) and len(quotes) < MAX_QUOTES:
            covered |= found
            quote = _quote(paragraphs, index)
            if not any(quote in earlier for _, earlier in quotes):
                quotes.append((number, quote))
    return quotes, covered


def _quote(paragraphs: list[str], index: int) -> str:
    """The whole paragraph. A title alone says nothing, so it brings everything below it."""
    lines = paragraphs[index].split("\n")
    lines = [line for line in lines if not _is_drawn(line)] or lines
    is_title = len(lines) == 1 and len(lines[0]) <= MAX_TITLE and lines[0][-1] not in ".!?"
    rest = paragraphs[index + 1 :] if is_title else []
    return "\n\n".join(["\n".join(lines), *rest])


def _is_drawn(line: str) -> bool:
    """A line such as "=====", drawn around a title."""
    return len(line) > 2 and set(line) <= set("=-_*─━═")


def _words(text: str) -> dict[str, str]:
    """The words that matter, as {comparable form: word as written}."""
    return {_base(w): w for w in re.findall(r"\w+", text.lower()) if w not in IGNORED}


def _base(word: str) -> str:
    """The same for "policies" and "policy", and for "annual" and "per year"."""
    return SAME.get(word) or _singular(word)


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _without_citations(quote: str) -> str:
    """ "goal[0]" in program code, or "[2]" in a report, would look like one of our citations, and
    "[1-3]" like a broken one. Then the quote gets round brackets. "row[i:j]" alone can stay."""
    if not _LIKE_CITATION.search(quote):
        return quote
    return quote.translate(str.maketrans("[]\u3010\u3011", "()()"))
