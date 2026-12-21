"""Open models such as GPT-OSS on Groq, through its OpenAI-compatible API.

Checked against https://console.groq.com/docs/api-reference on 2026-12-21.
"""

import httpx

from app.llm.base import ONE_LEVEL_MORE, LLMError, LLMRequest, LLMResponse
from app.llm.http import (
    UNEXPECTED,
    HttpProvider,
    incomplete,
    not_understood,
    token_count,
    usable_text,
)

URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqProvider(HttpProvider):
    name = "groq"

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        timeout_seconds: float,
        reasoning_effort: str = "medium",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model=model,
            url=URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self._reasoning_effort = reasoning_effort

    def generate(self, request: LLMRequest) -> LLMResponse:
        effort = self._reasoning_effort
        if request.think_longer:
            effort = ONE_LEVEL_MORE[effort]
        body = {
            "model": self.model,
            # Our rules stay apart from the documents, which are untrusted.
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "max_completion_tokens": request.max_output_tokens,  # its reasoning counts too
            "reasoning_effort": effort,
            "include_reasoning": False,
        }
        return self._parse(self._send(body, request.timeout_seconds))

    @staticmethod
    def _parse(response: httpx.Response) -> LLMResponse:
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
            if choice.get("finish_reason") == "content_filter" or message.get("refusal"):
                raise LLMError("model_declined")
            if choice.get("finish_reason") != "stop":
                raise incomplete(choice.get("finish_reason"))
            text = usable_text(message["content"])
            if "<think>" in text or "</think>" in text:
                raise ValueError("reasoning inside the answer")
            usage = data.get("usage") or {}
            return LLMResponse(
                text,
                token_count(usage.get("prompt_tokens")),
                token_count(usage.get("completion_tokens")),
            )
        except UNEXPECTED as exc:
            raise not_understood(exc) from exc
