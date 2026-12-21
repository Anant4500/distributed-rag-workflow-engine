from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMRequest:
    """`system` is our trusted instruction; `user` holds untrusted data (documents, question)."""

    system: str
    user: str
    max_output_tokens: int = 4096  # some models count their hidden "thinking" here too
    timeout_seconds: float | None = None  # shortens the provider's own limit, never extends it


@dataclass(frozen=True)
class LLMResponse:
    text: str
    # None when the provider does not report them. Never guess: usage figures must be real.
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMError(Exception):
    """A failed call. `code` is safe to store and show; details belong in the server log."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class LLMProvider(Protocol):
    name: str
    model: str
    # True if prompts leave our servers. Then only documents with consent may be used.
    is_external: bool

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Return the model's answer, or raise `LLMError`."""
        ...
