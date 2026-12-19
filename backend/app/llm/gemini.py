"""Google Gemini through its REST API.

Plain HTTP instead of Google's SDK: we need a single endpoint, and the same small pattern works
for other providers. Failed calls are never repeated automatically, because repeats use up the
limited free quota; the user can simply ask again.
"""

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
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self._url = f"{BASE_URL}/{quote(model, safe='')}:generateContent"
        self._client = httpx.Client(
            headers={"x-goog-api-key": api_key},  # a header, because URLs end up in logs
            timeout=timeout_seconds,
            transport=transport,  # tests pass a simulated one
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": {"maxOutputTokens": request.max_output_tokens},
        }
        try:
            response = self._client.post(self._url, json=body)
        except httpx.TimeoutException as exc:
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
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            usage = data.get("usageMetadata") or {}
            output = usage.get("candidatesTokenCount")
            if output is not None:
                output += usage.get("thoughtsTokenCount") or 0  # billed like normal output
            return LLMResponse(text.strip(), usage.get("promptTokenCount"), output)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.error("model answer not understood", extra={"error": type(exc).__name__})
            raise LLMError("model_unavailable") from exc
