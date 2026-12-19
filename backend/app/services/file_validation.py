"""Decides whether an uploaded file is acceptable. Nothing the client says is trusted.

The extension and MIME type are only claims made by the sender, so the content itself is checked
too. This is not a virus scan, and it does not prove a PDF is well-formed: that is found out when
the Week 4 worker extracts its text, away from the API process.
"""

import codecs
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import BinaryIO

from app.core.errors import PayloadTooLargeError, UnprocessableError

ALLOWED_TYPES = {".pdf": "application/pdf", ".txt": "text/plain"}
# Browsers send these when they don't recognise a file; the content check still applies.
_UNKNOWN_TYPES = {"", "application/octet-stream"}
_CHUNK = 1024 * 1024
_JOINERS = "\u200c\u200d"  # invisible, but needed to write Hindi, Marathi, Persian and others


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    mime_type: str
    size_bytes: int
    checksum: str


def clean_filename(raw: str) -> str:
    """Make a client-supplied name safe to store and display.

    Drops any folder part ("../../etc/passwd" -> "passwd") and invisible control characters,
    including the "right-to-left override" that can make "exe.fdp" look like "pdf.exe".
    """
    name = unicodedata.normalize("NFC", re.split(r"[\\/]", raw)[-1])
    name = "".join(c for c in name if c in _JOINERS or not unicodedata.category(c).startswith("C"))
    name = name.strip()
    stem, dot, extension = name.rpartition(".")
    return f"{stem[: 254 - len(extension)]}{dot}{extension}" if stem else name[:255]


def validate_upload(
    stream: BinaryIO, raw_filename: str, declared_type: str, max_bytes: int
) -> ValidatedFile:
    """Check a file and compute its size and SHA-256. Leaves the stream at the start."""
    filename = clean_filename(raw_filename)
    stem, _, suffix = filename.rpartition(".")
    expected_type = ALLOWED_TYPES.get(f".{suffix.lower()}") if stem else None
    if expected_type is None:
        raise UnprocessableError("unsupported_type", "Only PDF and TXT files are supported.")
    claimed = declared_type.split(";")[0].strip().lower()
    if claimed not in _UNKNOWN_TYPES and claimed != expected_type:
        raise UnprocessableError("type_mismatch", "The file type does not match its name.")

    size = 0
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")()
    stream.seek(0)
    while chunk := stream.read(_CHUNK):
        if size == 0 and expected_type == "application/pdf" and not chunk.startswith(b"%PDF-"):
            raise UnprocessableError("invalid_content", "This is not a valid PDF file.")
        size += len(chunk)
        if size > max_bytes:
            limit = f"{max_bytes / 1024 / 1024:g} MB"
            raise PayloadTooLargeError("file_too_large", f"Files can be at most {limit}.")
        digest.update(chunk)
        if expected_type == "text/plain":
            _check_text(decoder, chunk)
    if expected_type == "text/plain":
        _check_text(decoder, b"", final=True)
    if size == 0:
        raise UnprocessableError("empty_file", "The file is empty.")
    stream.seek(0)
    return ValidatedFile(filename, expected_type, size, digest.hexdigest())


def _check_text(decoder: codecs.IncrementalDecoder, chunk: bytes, final: bool = False) -> None:
    try:
        if "\x00" not in decoder.decode(chunk, final):
            return
    except UnicodeDecodeError:
        pass
    raise UnprocessableError(
        "invalid_content", "This is not a plain text file. Save it with UTF-8 encoding."
    )
