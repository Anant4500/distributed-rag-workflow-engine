"""What all providers behind an HTTP API have in common.

Plain HTTP instead of the providers' SDKs: we need a single endpoint of each. Failed calls are
never repeated automatically, because repeats use up the limited free quota; the user can simply
ask again.

The HTTP call itself is asynchronous, because only then can it be stopped at any moment, whatever it
is waiting for. `_send` hides this: for the rest of the app it is an ordinary function.
"""

import asyncio
import logging
import math

import httpx

from app.llm.base import LLMError

logger = logging.getLogger(__name__)

# What a reply in an unexpected format can raise while it is read.
UNEXPECTED = (ValueError, KeyError, TypeError, AttributeError, IndexError)


class HttpProvider:
    name: str
    is_external = True

    def __init__(
        self,
        *,
        model: str,
        url: str,
        headers: dict[str, str],
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self.model = model
        self._url = url
        self._headers = headers  # the key goes here, because URLs end up in logs
        self._timeout_seconds = timeout_seconds
        self._transport = transport  # tests pass a simulated one

    def _send(self, body: dict, timeout_seconds: float | None = None) -> httpx.Response:
        """Send one request. Every failure becomes an `LLMError` with a safe code."""
        try:
            response = self._post(body, min(self._timeout_seconds, timeout_seconds or math.inf))
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise LLMError("model_timeout") from exc
        except httpx.HTTPError as exc:
            logger.error("model not reachable", extra={"error": type(exc).__name__})
            raise LLMError("model_unavailable") from exc
        status = response.status_code
        if status != 200:
            # Only the status: an error text could repeat parts of the prompt.
            logger.error("model call failed", extra={"provider": self.name, "http_status": status})
            if status == 429:
                raise LLMError("model_quota_exceeded")
            if status == 413:
                raise LLMError("model_request_too_large")
            if status >= 500:
                raise LLMError("model_unavailable")
            raise LLMError("model_misconfigured")  # wrong key, model name or region
        return response

    def _post(self, body: dict, seconds: float) -> httpx.Response:
        """Send one request and read the whole reply, all within this time."""

        async def post() -> httpx.Response:
            # One limit for everything: finding the server, connecting, sending and reading.
            # httpx's own timeout alone starts again with each piece of data that arrives.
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


def incomplete(reason: object) -> LLMError:
    """For example too long. Half an answer could mislead, so it is not shown."""
    logger.error("model answer incomplete", extra={"finish_reason": str(reason)[:50]})
    return LLMError("model_incomplete")


def not_understood(exc: Exception) -> LLMError:
    logger.error("model answer not understood", extra={"error": type(exc).__name__})
    return LLMError("model_unavailable")


def usable_text(text: str) -> str:
    """The answer without spaces around it. Raises ValueError if it cannot be shown or stored."""
    text = text.strip()
    text.encode()  # fails for broken characters
    if not text or "\x00" in text:
        # Not the same as "not found": the model said nothing about the documents.
        raise ValueError("empty or unreadable answer")
    return text


def token_count(value: object) -> int | None:
    """A number of tokens, or None if it is missing or makes no sense."""
    return value if type(value) is int and value >= 0 else None
