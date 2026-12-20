"""Google Gemini through its REST API.

Plain HTTP instead of Google's SDK: we need a single endpoint, and the same small pattern works
for other providers. Failed calls are never repeated automatically, because repeats use up the
limited free quota; the user can simply ask again.

The HTTP call itself is asynchronous, because only then can it be stopped at any moment, whatever it
is waiting for. `generate` hides this: for the rest of the app it is an ordinary function.
"""

import asyncio
import logging
from urllib.parse import quote

import httpx

from app.llm.base import LLMError, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_BLOCKED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}


class GeminiProvider:
    name = "gemini"
    is_external = True

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        timeout_seconds: float,
        thinking_level: str = "low",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self._url = f"{BASE_URL}/{quote(model, safe='')}:generateContent"
        self._headers = {"x-goog-api-key": api_key}  # a header, because URLs end up in logs
        self._timeout_seconds = timeout_seconds
        self._thinking_level = thinking_level
        self._transport = transport  # tests pass a simulated one

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": {
                "maxOutputTokens": request.max_output_tokens,
                "thinkingConfig": {"thinkingLevel": self._thinking_level.upper()},
            },
        }
        try:
            response = self._post(body)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise LLMError("model_timeout") from exc
        except httpx.HTTPError as exc:
            logger.error("model unreachable", extra={"error": type(exc).__name__})
            raise LLMError("model_unavailable") from exc
        if response.status_code != 200:
            # Only the status: an error text could repeat parts of the prompt.
            logger.error("model call failed", extra={"http_status": response.status_code})
            if response.status_code == 429:
                raise LLMError("model_quota_exceeded")
            if response.status_code >= 500:
                raise LLMError("model_unavailable")
            raise LLMError("model_misconfigured")  # wrong key, model name or region
        return self._parse(response)

    def _post(self, body: dict) -> httpx.Response:
        """Send one request and read the whole reply, all within `timeout_seconds`."""

        async def post() -> httpx.Response:
            # One limit for everything: finding the server, connecting, sending and reading.
            # httpx's own timeout alone starts again with each piece of data that arrives.
            seconds = self._timeout_seconds
            async with (
                asyncio.timeout(seconds),
                httpx.AsyncClient(
                    headers=self._headers, timeout=seconds, transport=self._transport
                ) as client,
            ):
                return await client.post(self._url, json=body)

        # Not asyncio.run(): that would also wait for a name lookup that hangs.
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(post())
        finally:
            loop.close()

    @staticmethod
    def _parse(response: httpx.Response) -> LLMResponse:
        try:
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates or candidates[0].get("finishReason") in _BLOCKED:
                raise LLMError("model_declined")
            reason = candidates[0].get("finishReason")
            if reason != "STOP":
                # For example MAX_TOKENS. Half an answer could mislead, so it is not shown.
                logger.error("model answer incomplete", extra={"finish_reason": reason})
                raise LLMError("model_incomplete")
            parts = candidates[0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            text.encode()  # fails for broken characters, which could not be stored
            if not text or "\x00" in text:
                # Not the same as "not found": the model said nothing about the documents.
                raise ValueError("empty or unreadable answer")
            usage = data.get("usageMetadata") or {}
            output = _count(usage.get("candidatesTokenCount"))
            if output is not None:
                output += _count(usage.get("thoughtsTokenCount")) or 0  # billed as normal output
            return LLMResponse(text, _count(usage.get("promptTokenCount")), output)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.error("model answer not understood", extra={"error": type(exc).__name__})
            raise LLMError("model_unavailable") from exc


def _count(value: object) -> int | None:
    """A number of tokens, or None if it is missing or makes no sense."""
    return value if type(value) is int and value >= 0 else None
