import pytest

from app.services.text_processing import (
    CHUNK_SIZE,
    Page,
    UnprocessableDocumentError,
    chunk_pages,
    extract_pages,
    normalize,
)
from tests.pdf_files import encrypt, make_pdf

PDF = "application/pdf"


def _words(text: str) -> int:
    return len(text.split())


def _chunk(text: str, count=_words, max_tokens=512, max_chunks=100):
    return chunk_pages([Page(3, text)], count, max_tokens, max_chunks)


def test_pdf_pages_keep_their_numbers() -> None:
    pages = extract_pages(make_pdf("First page", "", "Third page"), PDF)
    assert pages == [Page(1, "First page"), Page(2, ""), Page(3, "Third page")]


def test_pdf_without_a_real_password_is_readable() -> None:
    assert extract_pages(encrypt(make_pdf("Open"), ""), PDF)[0].text == "Open"


@pytest.mark.parametrize(
    ("data", "mime_type", "code"),
    [
        (encrypt(make_pdf("Secret"), "pw"), PDF, "password_protected"),
        (make_pdf("", ""), PDF, "no_text"),
        (b"%PDF-1.7\nthis is not really a pdf", PDF, "unreadable_file"),
        (make_pdf("cut")[:200], PDF, "unreadable_file"),
        (b" \n\t ", "text/plain", "no_text"),
    ],
)
def test_bad_documents_have_a_clear_reason(data, mime_type, code) -> None:
    with pytest.raises(UnprocessableDocumentError) as excinfo:
        extract_pages(data, mime_type)
    assert excinfo.value.code == code


def test_normalize() -> None:
    assert normalize("\ufeffof\ufb01ce\x00  hours\t9\r\n\r\n\r\n\r\nto 5 \ud800") == (
        "office hours 9\n\nto 5"
    )


def test_short_text_is_one_chunk() -> None:
    chunks = _chunk("Just one line.")
    assert [(c.page_number, c.content) for c in chunks] == [(3, "Just one line.")]


def test_long_text_is_fully_covered_with_overlap() -> None:
    words = [f"word{i}" for i in range(1000)]
    chunks = _chunk(" ".join(words))
    assert all(len(c.content) <= CHUNK_SIZE for c in chunks)
    pieces = [c.content.split() for c in chunks]
    assert {word for piece in pieces for word in piece} == set(words)  # nothing lost or cut
    for left, right in zip(pieces, pieces[1:], strict=False):
        assert right[0] in left  # neighbours overlap


def test_cuts_prefer_paragraph_ends() -> None:
    first = "a " * 350 + "end."
    assert _chunk(first + "\n\n" + "b " * 400)[0].content == first


def test_text_without_spaces_still_finishes() -> None:
    chunks = _chunk("x" * 5000)
    assert sum(len(c.content) for c in chunks) == 5000


def test_chunks_respect_the_models_token_limit() -> None:
    text = "१२३४ " * 500
    chunks = _chunk(text, count=len, max_tokens=200)  # one token per character
    assert max(len(c.content) for c in chunks) <= 200


def test_too_many_chunks() -> None:
    with pytest.raises(UnprocessableDocumentError) as excinfo:
        _chunk("word " * 5000, max_chunks=3)
    assert excinfo.value.code == "too_long"
