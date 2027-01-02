import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, StringConstraints

from app.core.text import storable

_JOINERS = "\u200c\u200d"  # invisible, but needed to write Hindi, Marathi, Persian and others


def _only_visible(name: str) -> str:
    """Others see this name. Characters that change the direction of a text could make it look like
    a different one."""
    if any(unicodedata.category(c).startswith("C") and c not in _JOINERS for c in name):
        raise ValueError("The name contains characters that cannot be shown.")
    return name


PersonName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(_only_visible),
]
OrganizationName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=100),
    AfterValidator(_only_visible),
]
# For texts that only their author sees, such as a question. They may contain anything, and what
# cannot be stored is left out. Write it last: then it comes before all other rules.
Storable = BeforeValidator(lambda value: storable(value) if isinstance(value, str) else value)
