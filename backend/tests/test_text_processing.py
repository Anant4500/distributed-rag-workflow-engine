import pytest

from app.services.text_processing import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    Page,
    UnprocessableDocumentError,
    chunk_pages,
    extract_pages,
    normalize,
)
from tests.documents import HANDBOOK, LAB, PROGRAMS, PROJECTS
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


def test_indentation_is_kept_and_stray_symbols_are_not() -> None:
    """The symbols are from a real upload: code copied from a web page, with its copy buttons."""
    raw = "\uec026. Sudoku\r\n\uec03def solve():\r\n    if  x:\r\n\t\treturn 1   \r\n   \r\n one"
    assert normalize(raw) == "6. Sudoku\ndef solve():\n    if x:\n        return 1\n\none"


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("left\ue0b0right", "left right"),  # words are not joined
        ("left\ue0b0\uf0b7\U000f0001right", "left right"),  # several symbols, one space
        ("left \ue0b0 right", "left right"),
        ("left\ue0b0\nright\uf8ff", "left\nright"),
        ("\uf0b7 point", "point"),
        ("if x:\n    \ue003\ue004return 1", "if x:\n    return 1"),  # indentation is unchanged
    ],
)
def test_removed_symbols_leave_a_space_only_between_words(raw, clean) -> None:
    assert normalize(raw) == clean


@pytest.mark.parametrize(
    "text",
    [
        "∀x: √x ≥ 0 ∧ ∑a ≤ ∫f ± ∞ × ÷",
        "α β Δ π Ω",
        "← → ⇒ ⇔",
        "┌─┐\n│ │\n└─┘ ■ □ ☐ ☑ •",
        "👍🏽 👩\u200d💻 🇮🇳",
    ],
)
def test_real_symbols_are_kept(text) -> None:
    assert normalize(text) == text


def test_numbered_heading_starts_its_own_chunk() -> None:
    sections = [f"{n}. Title {n}\n\n" + f"    line of section {n}\n" * 15 for n in (5, 6, 7)]
    contents = [c.content for c in _chunk("\n".join(sections))]
    assert contents == [section.rstrip() for section in sections]  # no text of a neighbour


def test_long_section_continues_at_whole_lines() -> None:
    lines = [f"    line {n} of the program" for n in range(200)]
    chunks = _chunk("1. Program\n" + "\n".join(lines) + "\n\n2. Next\nend")
    assert chunks[-1].content == "2. Next\nend"
    assert all(len(c.content) <= CHUNK_SIZE for c in chunks)
    seen = [line for c in chunks for line in c.content.split("\n")]
    assert set(seen) == {"1. Program", *lines, "2. Next", "end"}  # nothing lost, no half lines


def test_short_numbered_points_stay_together() -> None:
    text = "\n\n".join(f"{n}. Short point" for n in range(1, 11))
    assert len(_chunk(text)) == 1


@pytest.mark.parametrize("sentences", [1, 3])
def test_numbered_list_is_not_torn_apart(sentences) -> None:
    point = "Check the battery and write down what the display shows." * sentences
    points = [f"{n}. {point}" for n in range(1, 101)]
    chunks = [c.content for c in _chunk("Intro.\n\n" + "\n\n".join(points) + "\n\nThe end.")]
    assert all(len(c) > CHUNK_SIZE / 2 for c in chunks[:-1])  # no tiny chunks
    assert all(any(point in c for c in chunks) for point in points)  # every point is complete


def test_long_numbered_paragraphs_are_sections() -> None:
    sections = [f"{n}. Program\n" + f"    line of program {n}\n" * 30 for n in range(1, 4)]
    contents = [c.content for c in _chunk("\n".join(sections))]
    assert contents == [section.rstrip() for section in sections]


def test_list_stays_with_the_text_around_it() -> None:
    points = "\n\n".join(f"{n}. " + "word " * 20 for n in range(1, 6))
    assert len(_chunk("Intro. " * 40 + f"\n\n{points}\n\nThe end.")) == 1


def test_short_sections_share_a_chunk() -> None:
    assert len(_chunk("1. Color\n\nIt is blue.\n\n2. Size\n\nIt is small.")) == 1


def test_heading_after_a_list_still_starts_a_chunk() -> None:
    points = "\n\n".join(f"{n}) " + "word " * 20 for n in range(1, 6))
    chunks = _chunk(f"1. Rules\n\nThese apply:\n\n{points}\n\nThat is all.\n\n2. Costs\n\nNone.")
    assert [c.content[:8] for c in chunks] == ["1. Rules", "2. Costs"]


def _assert_complete(text: str, chunks: list[str]) -> None:
    """Each chunk is a piece of the text, in order, and nothing between two chunks is missing."""
    end = 0
    for chunk in chunks:
        start = text.find(chunk, max(0, end - CHUNK_OVERLAP - 2))  # at most the overlap is repeated
        assert start != -1
        assert text[end:start].strip() == ""
        assert start + len(chunk) > end
        end = start + len(chunk)
    assert text[end:].strip() == ""


def test_underlined_headings_start_their_own_chunks() -> None:
    """A title between two drawn lines was missed: it ended up in the passage about something else,
    and its section began with a sentence of the section before it."""
    text = normalize(HANDBOOK)
    chunks = [c.content for c in _chunk(text)]
    assert PROJECTS in chunks  # exactly this section, from the line above its title to its end
    rule = "=" * 80
    for title in ("2. PRODUCT", "3. HR POLICIES", "4. KEY PROJECTS", "5. FREQUENTLY"):
        (chunk,) = [c for c in chunks if title in c]
        assert chunk.startswith(f"{rule}\n{title}")
    assert all(len(c) <= CHUNK_SIZE for c in chunks)
    _assert_complete(text, chunks)


@pytest.mark.parametrize("line", ["=====", "-----", "═════", "*****"])
@pytest.mark.parametrize("above", [True, False])
@pytest.mark.parametrize("gap", ["\n", "\n\n"])
def test_lines_around_a_title_can_look_different(line, above, gap) -> None:
    sections = [
        (f"{line}\n" if above else "") + f"{n}. Title\n{line}{gap}" + f"Text of part {n}. " * 15
        for n in (1, 2, 3)
    ]
    contents = [c.content for c in _chunk("\n\n".join(sections))]
    assert contents == [section.rstrip() for section in sections]


def test_a_drawn_line_alone_is_no_heading() -> None:
    points = "\n\n".join(f"{n}. " + "word " * 20 for n in range(1, 4))
    table = "-----\nApples 3\n-----\nPears 4\n-----"
    code = "1. Run this:\n```\nnpm start\n```"
    assert len(_chunk("Intro. " * 40 + f"\n\n{table}\n\n{points}\n\n-----\n\nEnd.")) == 1
    assert len(_chunk("Intro. " * 40 + f"\n\n{code}\n\n2. Open the page.")) == 1


def test_list_inside_an_underlined_section_stays_together() -> None:
    points = "\n\n".join(f"{n}. " + "word " * 20 for n in range(1, 6))
    text = "\n\n".join(f"=====\n{n}. Part\n=====\n\n{points}" for n in (1, 2))
    assert [c.content[:13] for c in _chunk(text)] == ["=====\n1. Part", "=====\n2. Part"]


@pytest.mark.parametrize("length", range(CHUNK_SIZE - 3, CHUNK_SIZE + 4))
def test_no_chunk_only_repeats_the_one_before(length) -> None:
    """The section before a heading is about as long as a chunk can be."""
    section = ("1. Part\n\n" + "word " * CHUNK_SIZE)[: length - 1] + "."
    text = f"{section}\n\n2. Next\n\nThe end."
    chunks = [c.content for c in _chunk(text)]
    assert len(chunks) == (2 if length <= CHUNK_SIZE else 3)
    assert all(len(c) <= CHUNK_SIZE for c in chunks)
    _assert_complete(text, chunks)


def test_each_of_eleven_programs_starts_its_own_chunk() -> None:
    text = normalize(LAB)
    chunks = [c.content for c in _chunk(text)]
    starts = [c.split("\n")[0] for c in chunks if c[0].isdigit()]
    assert starts == [f"{n}. {title}" for n, title in enumerate(PROGRAMS, 1)]
    assert not any("\ue000" <= char <= "\uf8ff" for char in text)
    _assert_complete(text, chunks)


def test_overlap_prefers_a_sentence_start() -> None:
    chunks = _chunk(" ".join(f"This is sentence number {n}." for n in range(100)))
    assert len(chunks) > 1
    assert all(c.content.startswith("This is") for c in chunks)
