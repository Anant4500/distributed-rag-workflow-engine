"""Google Gemini through its REST API."""

from urllib.parse import quote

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

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_BLOCKED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}


class GeminiProvider(HttpProvider):
    name = "gemini"

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        timeout_seconds: float,
        thinking_level: str = "low",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model=model,
            url=f"{BASE_URL}/{quote(model, safe='')}:generateContent",
            headers={"x-goog-api-key": api_key},
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self._thinking_level = thinking_level

    def generate(self, request: LLMRequest) -> LLMResponse:
        level = self._thinking_level
        if request.think_longer:
            level = ONE_LEVEL_MORE[level]
        body = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": {
                "maxOutputTokens": request.max_output_tokens,
                "thinkingConfig": {"thinkingLevel": level.upper()},
            },
        }
        return self._parse(self._send(body, request.timeout_seconds))

    @staticmethod
    def _parse(response: httpx.Response) -> LLMResponse:
        try:
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates or candidates[0].get("finishReason") in _BLOCKED:
                raise LLMError("model_declined")
            reason = candidates[0].get("finishReason")
            if reason != "STOP":
                raise incomplete(reason)
            parts = candidates[0]["content"]["parts"]
            text = usable_text("".join(p.get("text", "") for p in parts if not p.get("thought")))
            usage = data.get("usageMetadata") or {}
            output = token_count(usage.get("candidatesTokenCount"))
            if output is not None:
                output += token_count(usage.get("thoughtsTokenCount")) or 0  # billed as output
            return LLMResponse(text, token_count(usage.get("promptTokenCount")), output)
        except UNEXPECTED as exc:
            raise not_understood(exc) from exc
