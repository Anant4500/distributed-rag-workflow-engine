"""The result of a workflow, and the check of what a model wrote. Pure functions."""

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.schemas.workflows import SearchDocuments
from app.services.grounding import CitationError, check_answer

# The only section that needs no source, because nothing can prove that something is missing. It is
# not called "not in the documents": a report is written from passages and not from everything.
MISSING_HEADING = "What was not found"

_HEADING = re.compile(r"^#{1,4}[ \t]+(.+)$", re.MULTILINE)
_LIST_MARK = re.compile(r"^\s*(?:[-*\u2022]|\d{1,2}[.)])\s+")
_CITATION = re.compile(r"\[(\d{1,3})\]")  # check_answer has already rejected everything else


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(_Strict):
    heading: str | None = Field(max_length=200)
    text: str = Field(min_length=1, max_length=20_000)


class Reference(_Strict):
    """Only IDs. The text is looked up when it is shown (see app/services/citations.py)."""

    number: int = Field(ge=1)
    chunk_id: str
    document_id: str
    page_number: int | None


class Output(_Strict):
    """What a run stores. `notes` are written by our code, for example about what is missing."""

    sections: list[Section] = Field(max_length=12)
    citations: list[Reference]
    notes: list[str]


class Checked(_Strict):
    """A model's text after the check."""

    sections: list[Section] = Field(min_length=1, max_length=12)
    cited: list[int] = Field(min_length=1)
    left_out: int  # sections without any source

    @property
    def text(self) -> str:
        """Everything as one text again, for the next request."""
        return "\n\n".join(
            f"# {section.heading}\n{section.text}" if section.heading else section.text
            for section in self.sections
        )


def read_result(answer: str, allowed: set[int]) -> Checked | None:
    """Check a model's text. None if the model said that there is nothing to write.

    Raises `CitationError` if any citation is broken or names a source that the model did not get.
    These are the rules of the chat, and one more: a section without a source is left out.
    """
    result = check_answer(answer, max(allowed))
    if result is None:
        return None
    text, cited = result
    if not allowed.issuperset(cited):
        raise CitationError
    sections = _split(text)
    if len(sections) > 1 and sections[0][0] is None and not _CITATION.search(sections[0][1]):
        sections = sections[1:]  # an introduction such as "Here is the report:"
    kept = [(h, t) for h, t in sections if _CITATION.search(t) or _is_missing(h)]
    try:
        return Checked(
            sections=[Section(heading=heading, text=text) for heading, text in kept],
            cited=sorted({int(n) for _, text in kept for n in _CITATION.findall(text)}),
            left_out=len(sections) - len(kept),
        )
    except ValidationError:
        raise CitationError from None  # its message would repeat the text


def read_searches(answer: str, topic: str, limit: int) -> list[str]:
    """What to search for: always the topic itself, then what the model suggested, line by line.

    A suggestion can only become the words of one search in the documents that this person may use
    anyway. So a useless one is no danger, and is just left out if it is no valid search.
    """
    searches = [topic]
    for line in answer.splitlines():
        words = _LIST_MARK.sub("", line).strip(" \t\"'\u201c\u201d")
        if words.endswith(":"):
            continue  # "Here are the searches:"
        try:
            query = SearchDocuments(query=words).query
        except ValidationError:
            continue
        if query.casefold() not in (search.casefold() for search in searches):
            searches.append(query)
    return searches[:limit]


def _split(text: str) -> list[tuple[str | None, str]]:
    """The sections as (heading, text). A heading without text, such as a title, is dropped."""
    first, *rest = _HEADING.split(text)
    sections: list[tuple[str | None, str]] = [(None, first.strip())]
    for heading, body in zip(rest[::2], rest[1::2], strict=True):
        sections.append((_CITATION.sub("", heading).strip(" *#:"), body.strip()))
    return [(heading or None, body) for heading, body in sections if body]


def _is_missing(heading: str | None) -> bool:
    return heading is not None and heading.casefold() == MISSING_HEADING.casefold()
