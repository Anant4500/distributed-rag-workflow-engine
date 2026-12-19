"""Stand-in for a real model: free, instant, offline and predictable.

Used by all automated tests, and as the default so the app works without an API key.
"""

import json

from app.llm.base import LLMRequest, LLMResponse


class FakeProvider:
    name = "fake"
    model = "fake"
    is_external = False

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Quote the best source instead of reasoning about it."""
        source = json.loads(request.user)["sources"][0]
        quote = source["text"][:300].replace("[", "(").replace("]", ")")
        return LLMResponse(
            f"(Test mode: no AI model is connected.) The closest passage says: {quote} [1]"
        )
