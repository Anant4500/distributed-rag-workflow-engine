import unicodedata
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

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
