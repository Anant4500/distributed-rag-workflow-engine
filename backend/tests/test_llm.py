import json
import logging
import re
import socket
import threading
import time
from contextlib import contextmanager

import anyio.to_thread
import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.llm import LLMError, LLMRequest, LLMResponse, create_provider
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.services.embeddings import MODEL_DIMENSIONS, check_embedding_model
from app.services.grounding import check_answer
from tests.documents import HANDBOOK, LEAVE_POLICY, PROJECTS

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


def _reply(*parts: dict, reason: str | None = "STOP") -> dict:
    return {"candidates": [{"finishReason": reason, "content": {"parts": list(parts)}}]}


def _gemini(handler) -> GeminiProvider:
    """A real adapter on a simulated network: no request leaves this process."""
    return GeminiProvider(
        model="gemini-3.8-flash",
        api_key="test-key",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )


def _answering(body, status: int = 200) -> GeminiProvider:
    return _gemini(lambda _request: httpx.Response(status, content=json.dumps(body)))


def test_default_provider_is_fake() -> None:
    assert Settings.model_fields["llm_provider"].default == "fake"
    assert isinstance(create_provider(get_settings()), FakeProvider)


HR = HANDBOOK[HANDBOOK.index("3. HR POLICIES") : HANDBOOK.index("3.3 Travel")]
FITS = "The text that fits best:"


def _fake(question: str, *sources: str) -> str:
    """The fake provider's answer, after the same check as any other model's answer."""
    numbered = [{"number": n, "text": text} for n, text in enumerate(sources, 1)]
    data = json.dumps({"question": question, "sources": numbered})
    answer = FakeProvider().generate(LLMRequest(system="rules", user=data)).text
    assert answer.startswith(
        "(Test mode: no AI model is connected, so this is a quote and not an answer.) "
    )
    checked = check_answer(answer, len(sources))
    assert checked is not None
    assert checked[0] == answer  # no citation was invalid
    # Nothing is made up: each line stands in the source that is cited below it.
    body = answer.split("\n\n", 1)[1].split("\n\nWords of the question that are not")[0]
    for part in re.findall(r"(.+?)\n\n\[(\d+)\](?:\n\n|$)", body, re.DOTALL):
        assert all(line in sources[int(part[1]) - 1] for line in part[0].split("\n"))
    return answer


def test_fake_quotes_everything_below_a_matching_title() -> None:
    answer = _fake("What are the key projects?", "Something else.", PROJECTS)
    quote = "\n".join(line for line in PROJECTS.split("\n") if not line.startswith("==="))
    assert answer.endswith(f"{FITS}\n\n{quote}\n\n[2]")
    assert "Project Helios" in answer
    assert "Project Monsoon" in answer


def test_fake_quotes_only_the_paragraph_that_fits() -> None:
    helios, monsoon = PROJECTS.split("\n\n")[1:]
    assert _fake("What is Project Helios?", PROJECTS).endswith(f"{FITS}\n\n{helios}\n\n[1]")
    assert _fake("Who leads Project Monsoon?", PROJECTS).endswith(f"{FITS}\n\n{monsoon}\n\n[1]")


def test_fake_quotes_several_sources_if_the_question_asks_about_several_things() -> None:
    title, helios, monsoon = PROJECTS.split("\n\n")
    question = "Compare Helios with Monsoon"
    for sources in ([helios, LEAVE_POLICY, monsoon], [monsoon, LEAVE_POLICY, helios]):
        answer = _fake(question, *sources)
        assert answer.endswith(f"{FITS}\n\n{sources[0]}\n\n[1]\n\n{sources[2]}\n\n[3]")
    assert _fake(question, PROJECTS).endswith(f"{helios}\n\n[1]\n\n{monsoon}\n\n[1]")


def test_fake_finds_the_best_text_in_any_source() -> None:
    """A short passage can come first in the search although another one has the answer."""
    answer = _fake("How many sick days do I get?", LEAVE_POLICY, HR)
    assert "- Sick Leave: 11 days" in answer
    assert "[1]" not in answer
    policies = _fake("What are the HR policies and benefits for an employee?", LEAVE_POLICY, HR)
    assert "3.1 Remote and Hybrid" in policies
    assert "3.2 Leave and Time Off" in policies


@pytest.mark.parametrize(
    "question",
    [
        "What is the leave policy?",
        "How many days of annual leave do employees get?",
        "How many leave days per year?",
        "annual leave",
    ],
)
def test_fake_shows_every_side_if_documents_disagree(question) -> None:
    """Each claim stands above its own source, whatever the order of the search."""
    leave = HR[HR.index("3.2 Leave") :].strip()
    for sources in ([LEAVE_POLICY, HR], [HR, LEAVE_POLICY], [HR, PROJECTS, LEAVE_POLICY]):
        answer = _fake(question, *sources)
        assert FITS in answer
        assert f"{LEAVE_POLICY}\n\n[{sources.index(LEAVE_POLICY) + 1}]" in answer  # 20 days
        assert f"{leave}\n\n[{sources.index(HR) + 1}]" in answer  # 25 days
        assert "Project" not in answer


def test_repeated_text_of_neighbouring_passages_is_quoted_once() -> None:
    end = "Employees may carry over five days of leave."
    first, second = f"Leave is granted by the manager. {end}", f"{end} The stipend is $500."
    assert _fake("Which leave rules are there for days?", first, second).count(end) == 1
    assert _fake("How much is the stipend?", first, second).endswith("The stipend is $500.\n\n[2]")


def test_words_in_different_paragraphs_do_not_make_a_quote_fit() -> None:
    other = "Receipts are due after ten days.\n\nRevenue grew in the last year."
    assert "Receipts" not in _fake("How many leave days per year?", LEAVE_POLICY, other)
    assert "Revenue" not in _fake("How many leave days per year?", LEAVE_POLICY, other)


def test_fake_names_what_is_not_in_the_documents() -> None:
    answer = _fake("What dental benefits do employees get?", HR, LEAVE_POLICY)
    assert answer.endswith('Words of the question that are not in the quoted text: "dental".')
    assert "Words of the question" not in _fake("What is the leave policy?", LEAVE_POLICY)


def test_singular_and_plural_are_the_same_word() -> None:
    assert FITS in _fake("Which leave policies exist?", LEAVE_POLICY)
    assert FITS in _fake("project", "Two projects.")
    assert _fake("Which projects?", "One project.").endswith("One project.\n\n[1]")


def test_the_same_text_is_quoted_once() -> None:
    assert _fake("leave policy", LEAVE_POLICY, LEAVE_POLICY).endswith("[1]")


@pytest.mark.parametrize(
    "question",
    [
        "What is the dental insurance plan?",  # not in the document
        "How many vacation days do I get?",  # one common word is not enough
        "What about it?",  # no word that says anything
    ],
)
def test_fake_says_so_if_the_words_do_not_fit(question) -> None:
    answer = _fake(question, LEAVE_POLICY, HR)
    assert "which may not answer it" in answer
    assert FITS not in answer
    quotes = answer.split("says:\n\n")[1].split("\n\nWords of the question")[0]
    assert quotes == f"{LEAVE_POLICY}\n\n[1]"  # only what the search found closest


def test_quote_is_never_empty() -> None:
    assert "says:\n\n-----\n\nThe text.\n\n[1]" in _fake("Anything?", "-----\n\nThe text.")
    assert "says:\n\n=====\n\n[1]" in _fake("Anything?", "=====")


def test_numbers_in_a_quote_are_not_citations() -> None:
    for text in (
        "solve goal[2] = row[i:j]",
        "See solve [1, 2].",
        "See solve \u30102\u3011.",
        "solve in [1-3] days",
        "solve: queue = [] and board = [[0] * 8]",
        "solve [Source 7] or [1",
    ):
        data = json.dumps(
            {"question": "solve", "sources": [{"number": n, "text": text} for n in (1, 2)]}
        )
        answer = FakeProvider().generate(LLMRequest(system="rules", user=data)).text
        assert check_answer(answer, 2) == (answer, [1])


def test_harmless_brackets_in_a_quote_stay() -> None:
    assert "solve row[i:j] of the [HX] list" in _fake("solve", "solve row[i:j] of the [HX] list")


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
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}


# --- Settings of the model call -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "sent"), [("LOW", "LOW"), ("low", "LOW"), ("Medium", "MEDIUM"), ("high", "HIGH")]
)
def test_thinking_level_comes_from_the_environment(monkeypatch, value, sent) -> None:
    assert Settings.model_fields["llm_thinking_level"].default == "low"
    monkeypatch.setenv("LLM_THINKING_LEVEL", value)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=OK)

    provider = create_provider(Settings())
    provider._transport = httpx.MockTransport(handler)
    provider.generate(REQUEST)
    assert bodies[0]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == sent


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_THINKING_LEVEL", "minimal"),  # Google refuses it for gemini-3.8-flash
        ("LLM_THINKING_LEVEL", "a lot"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_TIMEOUT_SECONDS", "-1"),
        ("LLM_TIMEOUT_SECONDS", "inf"),
        ("LLM_TIMEOUT_SECONDS", "nan"),
        ("LLM_TIMEOUT_SECONDS", "121"),
    ],
)
def test_wrong_settings_are_refused_at_startup(monkeypatch, name, value) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings()


# --- The limit for the whole call -----------------------------------------------------------------


@contextmanager
def _server(*pieces: bytes, every: float):
    """A real server on this computer that sends its reply in pieces, then keeps quiet."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        connections = []

        def serve() -> None:
            connection, _ = listener.accept()
            connections.append(connection)
            try:
                for piece in pieces:
                    connection.sendall(piece)
                    time.sleep(every)
            except OSError:
                pass  # the client has gone, which is what the test wants

        threading.Thread(target=serve, daemon=True).start()
        yield f"http://127.0.0.1:{listener.getsockname()[1]}/"
        for connection in connections:
            connection.close()


def _real_network(url: str, timeout_seconds: float) -> GeminiProvider:
    provider = GeminiProvider(model="m", api_key="test-key", timeout_seconds=timeout_seconds)
    provider._url = url
    return provider


BODY = json.dumps(OK).encode()
HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(BODY)


@pytest.mark.parametrize(
    "pieces",
    [
        [],  # never answers
        [bytes([byte]) for byte in HEAD],  # one letter at a time: no single wait is long
        [HEAD, *(bytes([byte]) for byte in BODY)],
    ],
    ids=["silent", "slow headers", "slow answer"],
)
def test_the_limit_covers_the_whole_call(pieces) -> None:
    with _server(*pieces, every=0.05) as url:
        started = time.perf_counter()
        with pytest.raises(LLMError) as excinfo:
            _real_network(url, 0.5).generate(REQUEST)
        seconds = time.perf_counter() - started
    assert excinfo.value.code == "model_timeout"
    assert 0.4 < seconds < 1.5  # all pieces would take at least 2.5 seconds


def test_the_limit_covers_finding_the_server(monkeypatch) -> None:
    asked, released = threading.Event(), threading.Event()

    def hang(*_args, **_kwargs) -> list:
        asked.set()
        released.wait(5)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", hang)
    started = time.perf_counter()
    with pytest.raises(LLMError) as excinfo:
        _real_network("http://localhost:9/", 0.3).generate(REQUEST)
    seconds = time.perf_counter() - started
    released.set()
    assert asked.is_set()
    assert excinfo.value.code == "model_timeout"
    assert seconds < 1.5


def test_real_connection_inside_a_route() -> None:
    """The app runs its routes in threads that belong to another event loop."""
    with _server(HEAD + BODY, every=0) as url:
        provider = _real_network(url, 5)

        async def route():
            return await anyio.to_thread.run_sync(provider.generate, REQUEST)

        assert anyio.run(route).text == "Yes [1]."


# --- Replies that cannot be used ------------------------------------------------------------------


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
        (200, {}, "model_declined"),
        (200, {"candidates": "surprise"}, "model_unavailable"),
        (200, _reply(), "model_unavailable"),
        (200, _reply({"text": ""}), "model_unavailable"),
        (200, _reply({"text": " \n"}), "model_unavailable"),
        (200, _reply({"text": "only thoughts [1]", "thought": True}), "model_unavailable"),
        (200, _reply({"text": 5}), "model_unavailable"),
        (200, _reply({"text": "cannot be stored \x00 [1]"}), "model_unavailable"),
        (200, _reply({"text": "cannot be stored \ud800 [1]"}), "model_unavailable"),
        (200, _reply({"text": "Half an ans [1]"}, reason="MAX_TOKENS"), "model_incomplete"),
        (200, _reply({"text": "Yes [1]."}, reason=None), "model_incomplete"),
        (302, {}, "model_misconfigured"),
    ],
)
def test_gemini_failures_have_safe_codes(status, body, code) -> None:
    with pytest.raises(LLMError) as excinfo:
        _answering(body, status).generate(REQUEST)
    assert excinfo.value.code == code


@pytest.mark.parametrize("content", [b"", b"<html>busy</html>", BODY[:-20], b"\xff\xfe"])
def test_reply_that_is_not_json(content) -> None:
    with pytest.raises(LLMError) as excinfo:
        _gemini(lambda _request: httpx.Response(200, content=content)).generate(REQUEST)
    assert excinfo.value.code == "model_unavailable"


@pytest.mark.parametrize("count", ["50", -1, 1.5, True, None, []])
def test_strange_token_counts_are_unknown(count) -> None:
    body = {**OK, "usageMetadata": {"promptTokenCount": count, "candidatesTokenCount": count}}
    response = _answering(body).generate(REQUEST)
    assert response == LLMResponse("Yes [1].", None, None)


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (429, "model_quota_exceeded"),
        (503, "model_unavailable"),
        (httpx.ConnectError("down"), "model_unavailable"),
        (httpx.RemoteProtocolError("cut off"), "model_unavailable"),
        (httpx.ConnectTimeout("slow"), "model_timeout"),
    ],
)
def test_no_failure_is_repeated(failure, code) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if isinstance(failure, Exception):
            raise failure
        return httpx.Response(failure, headers={"retry-after": "0"})

    with pytest.raises(LLMError) as excinfo:
        _gemini(handler).generate(REQUEST)
    assert (excinfo.value.code, calls) == (code, 1)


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


def test_tests_cannot_reach_google(monkeypatch) -> None:
    """Two independent protections in conftest.py, whatever key the developer has in .env."""
    assert (get_settings().llm_provider, get_settings().llm_api_key) == ("fake", None)
    # Even an adapter with a key and no simulated network does not get out.
    provider = GeminiProvider(model="m", api_key="looks-real", timeout_seconds=5)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: pytest.fail("looked up"))
    with pytest.raises(AssertionError, match=r"contact generativelanguage\.googleapis\.com"):
        provider.generate(REQUEST)


def test_unsupported_embedding_model_is_refused_at_startup() -> None:
    assert get_settings().embedding_model in MODEL_DIMENSIONS
    with pytest.raises(RuntimeError, match="not supported"):
        check_embedding_model("BAAI/bge-large-en-v1.5")
