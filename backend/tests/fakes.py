"""Test doubles for the two AI models."""

import math
import re
import zlib

from app.llm import LLMError, LLMRequest, LLMResponse


class WordEmbedder:
    """Texts that share words get similar vectors. Instant, and good enough to test search.

    The similarity is: shared words / sqrt(words of one text * words of the other). Choose texts
    that are not at exactly 0.5, which is RETRIEVAL_MIN_SIMILARITY: there, the last digit decides,
    and it depends on the processor. Such a test can pass on one computer and fail on another.
    """

    max_tokens = 512

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts: list[str]):
        for text in texts:
            vector = [0.0] * 384
            for word in set(re.findall(r"\w+", text.lower())):
                vector[zlib.crc32(word.encode()) % 384] += 1.0
            length = math.sqrt(sum(x * x for x in vector)) or 1.0
            yield [x / length for x in vector]


class SpyLLM:
    """Pretends to be an external provider and remembers everything it was sent."""

    name = "spy"
    model = "spy-1"

    def __init__(self, answer: str = "Twenty days [1].", *, is_external: bool = True) -> None:
        self.answer = answer
        self.is_external = is_external
        self.error: str | None = None
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.error:
            raise LLMError(self.error)
        return LLMResponse(self.answer, input_tokens=1000, output_tokens=100)

    @property
    def everything_sent(self) -> str:
        return "".join(request.system + request.user for request in self.requests)
