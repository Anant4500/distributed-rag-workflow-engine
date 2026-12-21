"""The Groq adapter on a simulated network. No request leaves this process."""

import json
import logging
import socket
from functools import partial

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.llm import LLMError, LLMRequest, LLMResponse, create_provider, get_llm
from app.llm.groq import GroqProvider
from app.services import ingestion
from app.services.chat import ERROR_MESSAGES, NOTHING_ALLOWED_ANSWER
from app.services.embeddings import get_embedder
from app.services.grounding import CitationError, check_answer
from app.services.storage import DocumentStorage
from tests.fakes import WordEmbedder

REQUEST = LLMRequest(system="rules", user="private question")
LEAVE = "Employees get twenty days of paid leave every year"


def _reply(content: object = "Yes [1].", reason: object = "stop", **message) -> dict:
    return {
        "choices": [
            {
                "index": 0,
                "finish_reason": reason,
                "message": {"role": "assistant", "content": content, **message},
            }
        ],
        "usage": {"prompt_tokens": 50, "completion_tokens": 27, "total_tokens": 77},
    }


def _groq(handler, **options) -> GroqProvider:
    return GroqProvider(
        model="openai/gpt-oss-120b",
        api_key="test-key",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
        **options,
    )


def _answering(body: object, status: int = 200) -> GroqProvider:
    return _groq(lambda _request: httpx.Response(status, content=json.dumps(body)))


def _code(provider: GroqProvider) -> str:
    with pytest.raises(LLMError) as excinfo:
        provider.generate(REQUEST)
    return excinfo.value.code


# --- Choosing it ----------------------------------------------------------------------------------


def test_it_is_external_and_needs_its_own_key() -> None:
    """If `is_external` were False, documents without consent could be sent to Groq."""
    settings = get_settings().model_copy(
        update={"llm_provider": "groq", "llm_api_key": SecretStr("a-google-key")}
    )
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        create_provider(settings)
    groq = create_provider(settings.model_copy(update={"groq_api_key": SecretStr("test-key")}))
    assert isinstance(groq, GroqProvider)
    assert (groq.is_external, groq.name, groq.model) == (True, "groq", "openai/gpt-oss-120b")
    assert "a-google-key" not in str(groq._headers)


def test_gemini_never_gets_the_groq_key() -> None:
    settings = get_settings().model_copy(
        update={"llm_provider": "gemini", "groq_api_key": SecretStr("test-key")}
    )
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        create_provider(settings)


def test_a_key_alone_changes_nothing(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert create_provider(Settings()).is_external is False


@pytest.mark.parametrize("value", ["none", "xhigh", "a lot"])
def test_wrong_reasoning_effort_is_refused_at_startup(monkeypatch, value) -> None:
    monkeypatch.setenv("GROQ_REASONING_EFFORT", value)
    with pytest.raises(ValidationError, match="groq_reasoning_effort"):
        Settings()


# --- Request and reply ----------------------------------------------------------------------------


def test_request_and_response() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_reply())

    response = _groq(handler, reasoning_effort="high").generate(REQUEST)
    assert response == LLMResponse("Yes [1].", 50, 27)
    (request,) = seen
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    assert json.loads(request.content) == {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "rules"},
            {"role": "user", "content": "private question"},
        ],
        "max_completion_tokens": 4096,
        "reasoning_effort": "high",
        "include_reasoning": False,
    }


def test_reasoning_is_never_part_of_the_answer() -> None:
    assert _answering(_reply(reasoning="secret thoughts [1]")).generate(REQUEST).text == "Yes [1]."
    assert _code(_answering(_reply("<think>thoughts</think> Yes [1]."))) == "model_unavailable"


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (429, {}, "model_quota_exceeded"),
        (413, {}, "model_request_too_large"),
        (500, {}, "model_unavailable"),
        (503, {}, "model_unavailable"),
        (400, {}, "model_misconfigured"),
        (401, {}, "model_misconfigured"),
        (404, {}, "model_misconfigured"),
        (302, {}, "model_misconfigured"),
        (200, _reply("Half an ans [1]", "length"), "model_incomplete"),
        (200, _reply(reason=None), "model_incomplete"),
        (200, _reply(None, "tool_calls"), "model_incomplete"),
        (200, _reply("No.", "content_filter"), "model_declined"),
        (200, _reply(None, refusal="I cannot help."), "model_declined"),
        (200, _reply(None), "model_unavailable"),
        (200, _reply(""), "model_unavailable"),
        (200, _reply(" \n"), "model_unavailable"),
        (200, _reply(5), "model_unavailable"),
        (200, _reply("cannot be stored \x00 [1]"), "model_unavailable"),
        (200, _reply("cannot be stored \ud800 [1]"), "model_unavailable"),
        (200, {}, "model_unavailable"),
        (200, {"choices": []}, "model_unavailable"),
        (200, {"choices": "surprise"}, "model_unavailable"),
        (200, {"choices": [{"finish_reason": "stop", "message": None}]}, "model_unavailable"),
        (200, ["surprise"], "model_unavailable"),
    ],
)
def test_failures_have_safe_codes(status, body, code) -> None:
    assert _code(_answering(body, status)) == code
    assert code in ERROR_MESSAGES


@pytest.mark.parametrize("content", [b"", b"<html>busy</html>", b'{"choices": [', b"\xff\xfe"])
def test_reply_that_is_not_json(content) -> None:
    provider = _groq(lambda _request: httpx.Response(200, content=content))
    assert _code(provider) == "model_unavailable"


@pytest.mark.parametrize("count", ["50", -1, 1.5, True, None, []])
def test_strange_token_counts_are_unknown(count) -> None:
    body = _reply() | {"usage": {"prompt_tokens": count, "completion_tokens": count}}
    assert _answering(body).generate(REQUEST) == LLMResponse("Yes [1].", None, None)
    assert _answering(_reply() | {"usage": None}).generate(REQUEST).input_tokens is None


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (429, "model_quota_exceeded"),
        (400, "model_misconfigured"),
        (503, "model_unavailable"),
        (httpx.ConnectError("down"), "model_unavailable"),
        (httpx.ReadTimeout("slow"), "model_timeout"),
    ],
)
def test_no_failure_is_repeated_or_leaked(failure, code, caplog) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if isinstance(failure, Exception):
            raise failure
        body = {"error": {"message": "bad: private question"}}
        return httpx.Response(failure, headers={"retry-after": "0"}, json=body)

    with caplog.at_level(logging.DEBUG):
        assert (_code(_groq(handler)), calls) == (code, 1)
    logged = "".join(str(vars(record)) for record in caplog.records)
    assert "private question" not in logged
    assert "test-key" not in logged


def test_tests_cannot_reach_groq(monkeypatch) -> None:
    assert get_settings().groq_api_key is None
    provider = GroqProvider(model="m", api_key="looks-real", timeout_seconds=5)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: pytest.fail("looked up"))
    with pytest.raises(AssertionError, match=r"contact api\.groq\.com"):
        provider.generate(REQUEST)


# --- Its way of citing ----------------------------------------------------------------------------


def test_its_brackets_are_understood() -> None:
    answer = "Twenty days\u30101\u3011. Ask HR \u30102\u3011\u30103\u3011."
    assert check_answer(answer, 3) == ("Twenty days[1]. Ask HR [2][3].", [1, 2, 3])


@pytest.mark.parametrize(
    "answer",
    [
        "Twenty days \u30101\u2020L3-L5\u3011.",
        "Twenty days [1]. Ask HR \u30102\u2020source\u3011.",  # one right citation is not enough
        "Twenty days [1\u2020L3].",
    ],
)
def test_citations_with_line_numbers_are_rejected(answer) -> None:
    """We never number lines, so such a citation cannot be checked."""
    with pytest.raises(CitationError):
        check_answer(answer, 2)


# --- Consent, with the real adapter chosen by the settings ----------------------------------------


@pytest.mark.integration
def test_groq_gets_only_documents_with_consent(tenants, bucket, monkeypatch) -> None:
    sent: list[str] = []

    def network(request: httpx.Request) -> httpx.Response:
        sent.append(request.content.decode())
        return httpx.Response(200, json=_reply("Twenty days \u30101\u3011."))

    transport = httpx.MockTransport(network)
    monkeypatch.setattr("app.llm.GroqProvider", partial(GroqProvider, transport=transport))
    monkeypatch.setattr(get_settings(), "llm_provider", "groq")
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("test-key"))
    user, base = tenants.alice, f"/api/v1/organizations/{tenants.org_a}"
    monkeypatch.setitem(user.http.app.dependency_overrides, get_embedder, WordEmbedder)

    def add(text: str, *, allow: bool) -> str:
        jobs = []
        monkeypatch.setattr(ingestion, "send_job", lambda *job: jobs.append(job))
        files = {"file": ("policy.txt", text.encode())}
        document = user.http.post(f"{base}/documents", files=files).json()["id"]
        ingestion.process_job(*jobs[0], DocumentStorage(get_settings()), WordEmbedder)
        url = f"{base}/documents/{document}/external-ai"
        assert user.http.put(url, json={"allowed": allow}).status_code == 200
        return url

    def ask() -> dict:
        chat = user.http.post(f"{base}/conversations", json={"title": "Leave"}).json()["id"]
        question = {"question": "How many days of paid leave do employees get every year?"}
        response = user.http.post(f"{base}/conversations/{chat}/messages", json=question)
        assert response.status_code == 201, response.text
        return response.json()[1]

    get_llm.cache_clear()
    try:
        add(LEAVE + ". SECRET", allow=False)
        info = user.http.get(f"{base}/ai-info").json()
        assert (info["provider"], info["is_external"]) == ("groq", True)
        assert ask()["content"] == NOTHING_ALLOWED_ANSWER
        assert sent == []

        consent = add(LEAVE + ". Public handbook", allow=True)
        answer = ask()
        assert answer["content"] == "Twenty days [1]."
        assert "Public handbook" in answer["citations"][0]["snippet"]
        (body,) = sent
        assert "Public handbook" in body
        for private in ("SECRET", "policy.txt", user.email, "Org A"):
            assert private not in body

        assert user.http.put(consent, json={"allowed": False}).status_code == 200
        assert ask()["content"] == NOTHING_ALLOWED_ANSWER
        assert len(sent) == 1
    finally:
        get_llm.cache_clear()
