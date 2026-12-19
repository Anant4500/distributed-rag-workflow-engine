"""Password hashing with Argon2id.

Argon2 is deliberately slow and memory-hungry, so someone who steals the database can only try a
few guesses per second. Each hash contains its own random salt and settings.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()

# Verified when an email is unknown, so "no such user" takes as long as "wrong password".
# Otherwise response times would reveal which emails have accounts.
_DUMMY_HASH = _hasher.hash("no-account-uses-this-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None
