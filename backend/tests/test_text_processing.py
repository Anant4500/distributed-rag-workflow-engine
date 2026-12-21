import pytest

from app.services.text_processing import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    Page,
    UnprocessableDocumentError,
    chunk_pages,
    extract_pages,
    normalize,
    texts_to_embed,
)
from scripts.eval.run import load_documents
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


# --- Whole paragraphs -----------------------------------------------------------------------------


def _paragraph(name: str, length: int) -> str:
    text = f"{name} starts here."
    while len(text) < length - 30:
        text += f" More about {name}."
    return text


@pytest.mark.parametrize("lengths", [(300,) * 12, (700,) * 6, (260, 900, 150, 260, 990, 300, 600)])
def test_chunks_start_and_end_with_whole_paragraphs(lengths) -> None:
    paragraphs = [_paragraph(f"P{n}", length) for n, length in enumerate(lengths)]
    chunks = [chunk.content for chunk in _chunk("\n\n".join(paragraphs))]
    assert all(set(chunk.split("\n\n")) <= set(paragraphs) for chunk in chunks)
    assert all(any(p in chunk for chunk in chunks) for p in paragraphs)  # nothing lost
    assert all(len(chunk) <= CHUNK_SIZE for chunk in chunks)


def test_a_chunk_never_starts_with_an_unclear_them() -> None:
    """The real case: a passage began with "Company data on them" and "laptops" came next."""
    text = load_documents()["information-security.txt"]
    chunks = [chunk.content for chunk in _chunk(text)]
    about_phones = [chunk for chunk in chunks if "Company data on them can be erased" in chunk]
    assert about_phones
    assert all("Private phones may be used" in chunk for chunk in about_phones)


def test_a_tiny_chunk_is_filled_up_instead() -> None:
    """Known limit: then a long paragraph is cut inside, but both parts share whole sentences."""
    tiny, long = _paragraph("Tiny", 80), _paragraph("Long", 980)
    chunks = [chunk.content for chunk in _chunk(f"{tiny}\n\n{long}")]
    assert len(chunks) == 2
    assert chunks[0].startswith(f"{tiny}\n\nLong starts here.")
    assert chunks[1].startswith("More about Long.")


def test_a_heading_is_repeated_with_its_text() -> None:
    before, after = _paragraph("Before", 900), _paragraph("After", 500)
    chunks = [chunk.content for chunk in _chunk(f"{before}\n\nWarranty\n\n{after}")]
    assert chunks == [f"{before}\n\nWarranty", f"Warranty\n\n{after}"]


def test_only_a_too_long_paragraph_is_cut_inside() -> None:
    short, long = _paragraph("Short", 400), _paragraph("Long", 2500)
    chunks = [chunk.content for chunk in _chunk(f"{short}\n\n{long}\n\n{short}")]
    assert chunks[0] == short
    assert chunks[1].startswith("Long starts here.")
    parts = [chunk for chunk in chunks if chunk.startswith("More about Long.")]
    assert len(parts) == 2  # they begin with a whole sentence
    assert chunks[-1].endswith(short)


# --- Titles for the vectors -----------------------------------------------------------------------


def _embedded(text: str, max_tokens: int = 512) -> tuple[list[str], list[str]]:
    chunks = _chunk(text, max_tokens=max_tokens)
    return [c.content for c in chunks], texts_to_embed(chunks, _words, max_tokens)


def test_later_chunks_are_embedded_with_the_title() -> None:
    text = "HX-200 - Manual\n\n" + "\n\n".join(_paragraph(f"P{n}", 700) for n in range(3))
    stored, embedded = _embedded(text)
    assert len(stored) == 3
    assert embedded == [stored[0], *(f"HX-200 - Manual\n\n{chunk}" for chunk in stored[1:])]


def test_without_a_title_nothing_is_added() -> None:
    stored, embedded = _embedded("\n\n".join(_paragraph(f"P{n}", 700) for n in range(3)))
    assert embedded == stored
    assert texts_to_embed([], _words, 512) == []


def test_the_title_never_pushes_text_out_of_the_model() -> None:
    title = "a title of twenty very short words " + "x " * 12 + "y"
    text = f"{title}\n\n" + " ".join(f"word{n}" for n in range(300))
    stored, embedded = _embedded(text, max_tokens=50)
    assert max(map(_words, embedded)) <= 50
    pairs = list(zip(stored[1:], embedded[1:], strict=True))
    assert any(one == other for one, other in pairs)  # full, so it stays without the title
    assert all(other in (one, f"{title}\n\n{one}") for one, other in pairs)
