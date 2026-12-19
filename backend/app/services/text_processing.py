"""Turns a stored file into clean, page-aware chunks of text. No database, no network.

Chunks are the unit of search: the question is compared with each chunk, and an answer cites the
chunk's page. Too large and they mix topics; too small and they lose context. Neighbours overlap
a little, so a sentence at a boundary is complete in at least one of them.
"""

import io
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError

CHUNK_SIZE = 1000  # characters: roughly 150-200 English words
CHUNK_OVERLAP = 150
# Change this whenever extraction or chunking changes, so old chunks can be recognised.
CHUNKER_VERSION = f"v1-{CHUNK_SIZE}-{CHUNK_OVERLAP}"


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
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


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


def _split(text: str, count_tokens: Callable[[str], int], max_tokens: int):
    start = 0
    while start < len(text):
        end = _end_of_chunk(text, start, CHUNK_SIZE)
        # The embedding model ignores everything after its token limit. English stays well below
        # it, but numbers and other scripts need more tokens per character.
        while count_tokens(text[start:end]) > max_tokens and end - start > 1:
            end = _end_of_chunk(text, start, (end - start) * 3 // 4)
        if content := text[start:end].strip():
            yield content
        if end >= len(text):
            return
        overlap = min(CHUNK_OVERLAP, (end - start) // 4)
        # Begin at a whole word, and always move forward.
        space = text.find(" ", end - overlap, end)
        start = space + 1 if space != -1 else end


def _end_of_chunk(text: str, start: int, size: int) -> int:
    """Choose the best place to cut: after a paragraph, else a line, a sentence, or a word."""
    size = max(size, 1)
    end = start + size
    if end >= len(text):
        return len(text)
    for separator in ("\n\n", "\n", ". ", " "):
        cut = text.rfind(separator, start + size // 2, end)
        if cut != -1:
            return cut + len(separator)
    return end
