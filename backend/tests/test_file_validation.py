import hashlib
import io

import pytest

from app.core.errors import AppError
from app.services.file_validation import clean_filename, validate_upload

PDF = b"%PDF-1.7\nfake body"


def _validate(content: bytes, name: str, declared: str = "", max_bytes: int = 1000):
    return validate_upload(io.BytesIO(content), name, declared, max_bytes)


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\me\\notes.txt", "notes.txt"),
        ("a\r\nSet-Cookie: x.pdf", "aSet-Cookie: x.pdf"),
        ("invoice\u202efdp.txt", "invoicefdp.txt"),  # right-to-left override
        ("क्‍ष अहवाल.pdf", "क्‍ष अहवाल.pdf"),  # Marathi name with a joiner stays intact
        ("x" * 400 + ".pdf", "x" * 251 + ".pdf"),
    ],
)
def test_clean_filename(raw, clean) -> None:
    assert clean_filename(raw) == clean


def test_valid_files_are_measured_and_rewound() -> None:
    stream = io.BytesIO(PDF)
    result = validate_upload(stream, "A.PDF", "application/pdf", 1000)
    assert result.mime_type == "application/pdf"
    assert result.size_bytes == len(PDF)
    assert result.checksum == hashlib.sha256(PDF).hexdigest()
    assert stream.tell() == 0


def test_browser_type_parameters_and_unknown_types_are_accepted() -> None:
    assert _validate("héllo".encode(), "a.txt", "text/plain; charset=utf-8").size_bytes == 6
    assert _validate(PDF, "a.pdf", "application/octet-stream")


@pytest.mark.parametrize(
    ("content", "name", "declared", "code"),
    [
        (b"MZ...", "virus.exe", "", "unsupported_type"),
        (PDF, "no-extension", "", "unsupported_type"),
        (PDF, ".pdf", "", "unsupported_type"),
        (PDF, "", "", "unsupported_type"),
        (PDF, "page.pdf", "text/html", "type_mismatch"),
        (b"MZ this is a program", "renamed.pdf", "application/pdf", "invalid_content"),
        (b"text\x00binary", "a.txt", "text/plain", "invalid_content"),
        (b"\xff\xfeh\x00i\x00", "utf16.txt", "text/plain", "invalid_content"),
        (b"cut off \xe2\x82", "a.txt", "text/plain", "invalid_content"),
        (b"", "empty.txt", "text/plain", "empty_file"),
        (b"", "empty.pdf", "application/pdf", "empty_file"),
        (b"a" * 1001, "big.txt", "text/plain", "file_too_large"),
    ],
)
def test_unacceptable_files_are_rejected(content, name, declared, code) -> None:
    with pytest.raises(AppError) as excinfo:
        _validate(content, name, declared)
    assert excinfo.value.code == code


def test_character_split_across_read_chunks_is_valid(monkeypatch) -> None:
    monkeypatch.setattr("app.services.file_validation._CHUNK", 1)
    assert _validate("€ अ".encode(), "a.txt").size_bytes == 7
