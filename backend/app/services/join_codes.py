"""The "organization ID" that people enter once to join, such as "ACME-7K3P-9QXM".

In our code it is called "join code", because `organization_id` is already the internal number of an
organization. It is not a password: many people know it.
"""

import re
import secrets
import unicodedata

# Without characters that look alike (0 and O, 1 and I and L), because people type it from a message
# or hear it on the phone.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_RANDOM_LENGTH = 8  # more than 800 billion possibilities
_LETTERS_FOR_DIGITS = str.maketrans("01", "OI")  # only for the first part, which has no digits


def new_join_code(name: str) -> str:
    """The first part comes from the name, and only helps people to recognize the ID."""
    letters = unicodedata.normalize("NFKD", name).upper()
    prefix = re.sub(r"[^A-Z]", "", letters)[:4] or "ORG"
    return _with_dashes(prefix, "".join(secrets.choice(_ALPHABET) for _ in range(_RANDOM_LENGTH)))


def read_join_code(typed: str) -> str | None:
    """The ID as it is stored, however somebody typed it: small letters, spaces, no dashes."""
    characters = re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKC", typed).upper())
    prefix, random = characters[:-_RANDOM_LENGTH], characters[-_RANDOM_LENGTH:]
    return _with_dashes(prefix.translate(_LETTERS_FOR_DIGITS), random) if prefix else None


def _with_dashes(prefix: str, random: str) -> str:
    return f"{prefix}-{random[:4]}-{random[4:]}"
