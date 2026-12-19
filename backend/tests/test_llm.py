import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.llm import LLMError, LLMRequest, create_provider
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.services.embeddings import MODEL_DIMENSIONS, check_embedding_model

REQUEST = LLMRequest(system="rules", user="private question")
OK = {
    "candidates": [
        {
            "finishReason": "STOP",
            "content": {"parts": [{"text": "hmm", "thought": True}, {"text": "Yes [1]."}]},
        }
    ],
    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 7, "thoughtsTokenCount": 20},
}


def _gemini(handler) -> GeminiProvider:
    """A real adapter on a simulated network: no request leaves this process."""
    return GeminiProvider(
        model="gemini-3.8-flash",
        api_key="test-key",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )


def _answering(body, status: int = 200) -> GeminiProvider:
    return _gemini(lambda _request: httpx.Response(status, json=body))


def test_default_provider_is_fake() -> None:
    assert Settings.model_fields["llm_provider"].default == "fake"
    assert isinstance(create_provider(get_settings()), FakeProvider)


def test_only_the_local_provider_is_not_external() -> None:
    """All consent rules depend on this flag. If it were False for Gemini, every document could be
    sent to Google without consent."""
    assert create_provider(get_settings()).is_external is False
    gemini = create_provider(
        get_settings().model_copy(
            update={"llm_provider": "gemini", "llm_api_key": SecretStr("test-key")}
        )
    )
    assert isinstance(gemini, GeminiProvider)
    assert gemini.is_external is True


def test_gemini_needs_a_key() -> None:
    settings = get_settings().model_copy(update={"llm_provider": "gemini"})
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        create_provider(settings)


def test_gemini_request_and_response() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    response = _gemini(handler).generate(REQUEST)
    assert (response.text, response.input_tokens, response.output_tokens) == ("Yes [1].", 50, 27)
    assert seen[0].url.path == "/v1beta/models/gemini-3.8-flash:generateContent"
    assert "test-key" not in str(seen[0].url)
    assert seen[0].headers["x-goog-api-key"] == "test-key"
    body = json.loads(seen[0].content)
    assert body["systemInstruction"]["parts"][0]["text"] == "rules"
    assert body["contents"][0]["parts"][0]["text"] == "private question"
    assert "tools" not in body


def test_missing_usage_is_unknown_not_zero() -> None:
    response = _answering({"candidates": OK["candidates"]}).generate(REQUEST)
    assert (response.input_tokens, response.output_tokens) == (None, None)


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (429, {}, "model_quota_exceeded"),
        (503, {}, "model_unavailable"),
        (403, {}, "model_misconfigured"),
        (404, {}, "model_misconfigured"),
        (200, {"promptFeedback": {"blockReason": "SAFETY"}}, "model_declined"),
        (200, {"candidates": [{"finishReason": "SAFETY"}]}, "model_declined"),
        (200, {"candidates": [{"finishReason": "MAX_TOKENS"}]}, "model_incomplete"),
        (200, {"candidates": [{"finishReason": "STOP"}]}, "model_unavailable"),
        (200, ["surprise"], "model_unavailable"),
    ],
)
def test_gemini_failures_have_safe_codes(status, body, code) -> None:
    with pytest.raises(LLMError) as excinfo:
        _answering(body, status).generate(REQUEST)
    assert excinfo.value.code == code


def test_gemini_fails_once_without_retrying_or_leaking(caplog) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": {"message": "bad: private question"}})

    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError):
        _gemini(handler).generate(REQUEST)
    assert calls == 1
    logged = "".join(str(vars(record)) for record in caplog.records)
    assert "private question" not in logged
    assert "test-key" not in logged


def test_gemini_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError) as excinfo:
        _gemini(handler).generate(REQUEST)
    assert excinfo.value.code == "model_timeout"


def test_unsupported_embedding_model_is_refused_at_startup() -> None:
    assert get_settings().embedding_model in MODEL_DIMENSIONS
    with pytest.raises(RuntimeError, match="not supported"):
        check_embedding_model("BAAI/bge-large-en-v1.5")
