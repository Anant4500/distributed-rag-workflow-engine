"""Turns a stored file into clean, page-aware chunks of text. No database, no network.

Chunks are the unit of search: the question is compared with each chunk, and an answer cites the
chunk's page. Too large and they mix topics; too small and they lose context. A chunk consists of
whole paragraphs, because one that starts with "Data on them can be erased" is misunderstood. Only
a paragraph that is too long for one chunk is cut inside. A numbered heading starts a new chunk, so
that "6. Sudoku solver" is not hidden behind the end of a long section 5.

Neighbours overlap a little: by short whole paragraphs, such as a heading, or within a paragraph
that was cut, by whole sentences.
"""

import io
import re
import unicodedata
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError

CHUNK_SIZE = 1000  # characters: roughly 150-200 English words
CHUNK_OVERLAP = 150
# Change this whenever extraction, chunking or the text for the vectors changes, so old chunks can
# be recognised.
CHUNKER_VERSION = f"v4-{CHUNK_SIZE}-{CHUNK_OVERLAP}-title"

MIN_SECTION = 200  # a shorter section shares its chunk with the next one
MAX_POINT = CHUNK_SIZE // 2  # a longer numbered paragraph is a section, not a point of a list
MAX_INDENT = 40
MAX_TITLE_LENGTH = 120
_NUMBERED = re.compile(r"\d{1,3}[.)] \S")  # "6. Title" or "6) Title"
# The same with a drawn line such as "=====" below it, and maybe another one above it.
_RULE = r"[=\-_*─━═]{3,}"
_UNDERLINED = re.compile(rf"(?:{_RULE}\n)?\d{{1,3}}[.)] \S.*\n{_RULE}(?=\n|\Z)")
# Characters without an official meaning. Other programs use them for their own symbols and they
# show up as empty boxes, for example where a web page had a copy button.
_PRIVATE_USE = re.compile("[\ue000-\uf8ff\U000f0000-\U0010fffd]+")


class UnprocessableDocumentError(Exception):
    """The document itself is the problem, so trying again would not help."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Page:
    number: int | None  # None when the format has no pages
    text: str


@dataclass(frozen=True)
class Chunk:
    page_number: int | None
    content: str


def _nothing() -> None:
    pass


def extract_pages(
    data: bytes, mime_type: str, on_page: Callable[[], None] = _nothing
) -> list[Page]:
    """Read a file's text. `on_page` is called regularly, to show that work is progressing."""
    if mime_type == "application/pdf":
        pages = _extract_pdf(data, on_page)
    else:
        pages = [Page(None, normalize(data.decode("utf-8")))]
    if not any(page.text for page in pages):
        raise UnprocessableDocumentError("no_text")  # for example a scanned PDF: only images
    return pages


def _extract_pdf(data: bytes, on_page: Callable[[], None]) -> list[Page]:
    pages = []
    try:
        reader = PdfReader(io.BytesIO(data))
        # Many PDFs are "encrypted" with an empty password; those can be read by anyone.
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnprocessableDocumentError("password_protected")
        total = len(reader.pages)
    except (UnprocessableDocumentError, MemoryError):
        raise
    except FileNotDecryptedError as exc:
        raise UnprocessableDocumentError("password_protected") from exc
    except Exception as exc:  # pypdf raises many different types for damaged files
        raise UnprocessableDocumentError("unreadable_file") from exc
    for index in range(total):
        on_page()  # outside the try: its errors are not the document's fault
        try:
            text = reader.pages[index].extract_text()
        except MemoryError:
            raise
        except Exception as exc:
            # Failing beats silently skipping a page: an answer could otherwise be wrong
            # without anyone noticing.
            raise UnprocessableDocumentError("unreadable_file") from exc
        pages.append(Page(index + 1, normalize(text)))
    return pages


def normalize(text: str) -> str:
    """Clean text without changing its meaning."""
    # NFKC turns look-alikes into plain letters, for example the PDF ligature "ﬁ" into "fi".
    text = unicodedata.normalize("NFKC", text)
    # PostgreSQL cannot store NUL or lone surrogates, and broken PDFs do contain them.
    text = text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")
    text = text.replace("\r\n", "\n").replace("\r", "\n").removeprefix("\ufeff")
    text = _PRIVATE_USE.sub(_gap, text)
    text = re.sub(r"(?<=\S)[^\S\n]+", " ", text).replace(" \n", "\n")
    text = re.sub(r"(?m)^[^\S\n]+", _indent, text)
    text = re.sub(r"(?m)^ +$", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n").rstrip()


def _gap(match: re.Match[str]) -> str:
    """What replaces removed symbols: a space if two words would otherwise be joined.

    Nowhere else: at the start of a line, a space would change the indentation.
    """
    start, end = match.span()
    before, after = match.string[max(start - 1, 0) : start], match.string[end : end + 1]
    return " " if before.strip() and after.strip() else ""


def _indent(match: re.Match[str]) -> str:
    """Keep the space before a line: in program code and nested lists it has a meaning."""
    width = len(match[0].expandtabs(4))
    return " " * min(width, MAX_INDENT) if width > 1 else ""  # a single space is an accident


def chunk_pages(
    pages: list[Page], count_tokens: Callable[[str], int], max_tokens: int, max_chunks: int
) -> list[Chunk]:
    """Split pages into overlapping chunks. A chunk never spans pages, so its citation is exact."""
    chunks: list[Chunk] = []
    for page in pages:
        for content in _split(page.text, count_tokens, max_tokens):
            chunks.append(Chunk(page.number, content))
            if len(chunks) > max_chunks:
                raise UnprocessableDocumentError("too_long")
    return chunks


def texts_to_embed(
    chunks: list[Chunk], count_tokens: Callable[[str], int], max_tokens: int
) -> list[str]:
    """What the vectors are made from: each chunk below the title of its document.

    "Hold the side button for 20 seconds" does not say for which device, so a question about the
    HX-200 would not find it. The first chunk has the title already. Only the vectors know it: what
    is stored and shown stays exactly the text of the document.
    """
    title = find_title(chunks[0].content) if chunks else None
    texts = [chunk.content for chunk in chunks]
    if title is None:
        return texts
    with_title = [texts[0], *(f"{title}\n\n{text}" for text in texts[1:])]
    # Beyond the limit the model would ignore the end of the text. Then the title is not worth it.
    return [
        long if count_tokens(long) <= max_tokens else text
        for long, text in zip(with_title, texts, strict=True)
    ]


def find_title(text: str) -> str | None:
    """The first line, if it looks like a title: short, no full sentence, and not the only text."""
    lines = [line.strip(" #*=-_\t") for line in text.splitlines()]
    lines = [line for line in lines if any(character.isalpha() for character in line)]
    if len(lines) < 2 or len(lines[0]) > MAX_TITLE_LENGTH or lines[0][-1] in ".,;:!?":
        return None
    return lines[0]


def _split(text: str, count_tokens: Callable[[str], int], max_tokens: int):
    headings = _find_headings(text)
    start = section = 0
    while start < len(text):
        heading = _next_heading(headings, start, section)
        end = heading or _end_of_chunk(text, start, CHUNK_SIZE)
        # The embedding model ignores everything after its token limit. English stays well below
        # it, but numbers and other scripts need more tokens per character.
        while count_tokens(text[start:end]) > max_tokens and end - start > 1:
            end = _end_of_chunk(text, start, (end - start) * 3 // 4)
        if content := text[start:end].strip("\n").rstrip():  # keeps the first line's indentation
            yield content
        if end >= len(text):
            return
        if end == heading:
            start = section = end  # no overlap: a new section has a new topic
        else:
            overlap = min(CHUNK_OVERLAP, (end - start) // 4)
            start = _start_of_overlap(text, end - overlap, end)


def _find_headings(text: str) -> list[int]:
    """Where paragraphs begin that look like a numbered heading, such as "6. Title".

    Short numbered paragraphs directly after one another are not headings but the points of a list:
    they belong together and must not become one tiny chunk each. An underlined title is always a
    heading, and begins at the line above it if there is one.
    """
    headings = []
    after_point = False
    paragraphs = [(m.start(), m[0]) for m in re.finditer(r".+(?:\n.+)*", text)]
    are_points = [bool(_NUMBERED.match(p)) and len(p) < MAX_POINT for _, p in paragraphs]
    for (start, paragraph), is_point, before_point in zip(
        paragraphs, are_points, [*are_points[1:], False], strict=True
    ):
        in_list = is_point and (after_point or before_point)
        if _UNDERLINED.match(paragraph) or (_NUMBERED.match(paragraph) and not in_list):
            headings.append(start)
        after_point = is_point
    return headings


def _next_heading(headings: list[int], start: int, section: int) -> int | None:
    """The next heading, if it is within reach of a chunk starting at `start`."""
    index = bisect_left(headings, max(start + 1, section + MIN_SECTION))
    # "+ 2": the empty line before a heading does not count, because it is cut off later. Otherwise
    # a full chunk could end just before it, and the next chunk would only repeat the overlap.
    if index < len(headings) and headings[index] <= start + CHUNK_SIZE + 2:
        return headings[index]
    return None


def _start_of_overlap(text: str, earliest: int, end: int) -> int:
    """Begin at a paragraph. After a cut inside one, begin at a line, else a sentence, else a word.

    Never before `earliest`: always move on.
    """
    last = earliest + len(text[earliest:end].rstrip())
    if text[last:end].count("\n") > 1:  # cut between two paragraphs
        cut = text.find("\n\n", earliest, last)
        return cut + 2 if cut != -1 else end
    for separator in ("\n", ". ", " "):
        cut = text.find(separator, earliest, last)
        if cut != -1:
            return cut + len(separator)
    return end


def _end_of_chunk(text: str, start: int, size: int) -> int:
    """Choose the best place to cut: after a paragraph, else a line, a sentence, or a word."""
    size = max(size, 1)
    end = start + size
    if end >= len(text):
        return len(text)
    # A paragraph that would be cut starts the next chunk instead, unless this one became tiny.
    cut = text.rfind("\n\n", start + min(MIN_SECTION, size // 2), end)
    if cut != -1:
        return cut + 2
    for separator in ("\n", ". ", " "):
        cut = text.rfind(separator, start + size // 2, end)
        if cut != -1:
            return cut + len(separator)
    return end
