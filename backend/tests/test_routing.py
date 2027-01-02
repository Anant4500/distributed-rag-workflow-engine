"""Commands, choosing between two models, and the single try of the backup."""

import asyncio
import json
import time
from decimal import Decimal
from functools import partial
from types import SimpleNamespace

import httpx
import pytest
import redis
from pydantic import SecretStr, ValidationError
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.errors import UnprocessableError
from app.llm import (
    LLMError,
    LLMRequest,
    LLMResponse,
    create_provider,
    create_second_provider,
    get_llm,
    get_second_llm,
    is_any_external,
)
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.services import ingestion
from app.services.answer_cache import answer_version
from app.services.chat import NOTHING_ALLOWED_ANSWER, estimate_cost
from app.services.embeddings import get_embedder
from app.services.grounding import SYSTEM_PROMPT, system_prompt
from app.services.retrieval import search
from app.services.routing import Command, choose_model, kind_of, split_command
from app.services.storage import DocumentStorage
from tests.fakes import SpyLLM, WordEmbedder

LEAVE = "Employees get twenty days of paid leave every year"
QUESTION = "How many days of paid leave do employees get every year?"
TOPIC = "paid leave of employees every year"

# --- Commands -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "command", "question"),
    [
        ("/compare Helios and Monsoon", "compare", "Helios and Monsoon"),
        ("/Summarize\nthe leave policy", "summarize", "the leave policy"),
        ("/REASON:  Why did it grow?", "reason", "Why did it grow?"),
        ("Compare Helios and Monsoon", None, "Compare Helios and Monsoon"),
        ("What does /compare do?", None, "What does /compare do?"),
        ("/api/v1/users returns what?", None, "/api/v1/users returns what?"),
    ],
)
def test_the_command_is_taken_off(typed, command, question) -> None:
    assert split_command(typed) == (command, question)


@pytest.mark.parametrize(
    ("typed", "code"),
    [
        ("/comapre Helios and Monsoon", "unknown_command"),
        ("/compared Helios", "unknown_command"),
        ("/compare, Helios", "unknown_command"),
        ("/ Helios", "unknown_command"),
        ("/", "unknown_command"),
        ("/compare", "command_without_question"),
        ("/reason:  ", "command_without_question"),
    ],
)
def test_mistakes_get_a_hint(typed, code) -> None:
    with pytest.raises(UnprocessableError) as excinfo:
        split_command(typed)
    assert excinfo.value.code == code


def test_the_hint_names_all_commands() -> None:
    with pytest.raises(UnprocessableError, match=r'"/comapre".*/compare, /summarize, /reason'):
        split_command("/comapre a and b")


def test_a_task_never_replaces_the_rules() -> None:
    prompts = {system_prompt(command) for command in [None, *Command]}
    assert len(prompts) == 4
    assert all(prompt.startswith(SYSTEM_PROMPT) for prompt in prompts)


def test_each_command_has_its_own_saved_answers() -> None:
    settings = get_settings()
    versions = {answer_version("d", "g", "m", settings, command) for command in [None, *Command]}
    assert len(versions) == 4


# --- Choosing a model -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Compare Project Hyperion and Project Catalyst", "compare"),
        ("What is the difference between sick leave and paid leave?", "compare"),
        ("How do the two plans differ?", "compare"),
        ("Basic vs. Premium plan", "compare"),
        ("SUMMARIZE the leave policy", "summarize"),
        ("Give me an overview of the benefits", "summarize"),
        ("What are the main points of the travel policy?", "summarize"),
        ("Why did revenue grow in 2025?", "reasoning"),
        ("What are the pros and cons of remote work?", "reasoning"),
        ("Which policy is better for a new parent?", "reasoning"),
        ("Who founded Acme? When?", "multi_part"),
        ("Who founded Acme? When was that?", "multi_part"),
        ("Who is the CEO and when did they start?", "multi_part"),
        ("How many employees does Acme Corp have?", "simple"),
        ("When was Acme Corp founded?", "simple"),
        ("List all office addresses", "simple"),
        ("How many different offices are there?", "simple"),
        ("Which costs are above 500 euros?", "simple"),
        ("Who leads research and development?", "simple"),
        # Known mistakes: the rules see words, not the meaning.
        ("Which project is cheaper?", "simple"),
        ("What does the 'Compare Plans' page cost?", "compare"),
        ("Vergleiche Helios und Monsoon", "simple"),
    ],
)
def test_kinds_of_questions(question, kind) -> None:
    assert kind_of(question) == kind


def test_choosing() -> None:
    main, second = SpyLLM(), SpyLLM()

    def choose(command, question, second=second, *, rules: bool):
        route = choose_model(command, question, main, second, use_rules=rules)
        return route.model, route.backup, route.reason

    hard, easy = "Why did it grow?", "Who founded Acme?"
    assert choose(None, hard, rules=False) == (main, second, None)
    assert choose(None, hard, rules=True) == (second, main, "rule:reasoning")
    assert choose(None, easy, rules=True) == (main, second, "rule:simple")
    # Without the rules, the second model is only the backup, also for commands.
    assert choose(Command.COMPARE, easy, rules=False) == (main, second, "command:compare")
    assert choose(Command.COMPARE, easy, rules=True) == (second, main, "command:compare")
    for rules in (True, False):
        assert choose(Command.COMPARE, easy, None, rules=rules) == (main, None, "command:compare")
        assert choose(None, hard, None, rules=rules) == (main, None, None)


# --- Settings -------------------------------------------------------------------------------------

BOTH_KEYS = {"llm_api_key": SecretStr("google-key"), "groq_api_key": SecretStr("groq-key")}


def _settings(**changes) -> Settings:
    return get_settings().model_copy(update=BOTH_KEYS | changes)


@pytest.mark.parametrize(
    ("model", "backup", "expected"),
    [(False, None, False), (True, None, True), (False, False, False)]
    + [(True, False, True), (False, True, True), (True, True, True)],
)
def test_one_external_model_is_enough_to_need_consent(model, backup, expected) -> None:
    def llm(is_external: bool | None):
        return None if is_external is None else SimpleNamespace(is_external=is_external)

    assert is_any_external(llm(model), llm(backup)) is expected


def test_defaults_use_one_model_and_no_rules() -> None:
    assert Settings.model_fields["llm_second_provider"].default == "none"
    assert Settings.model_fields["llm_routing"].default == "off"
    assert create_second_provider(_settings(llm_provider="gemini")) is None  # a key is not enough


@pytest.mark.parametrize("second", ["none", "gemini", "groq"])
def test_test_mode_never_has_a_second_model(second) -> None:
    settings = _settings(llm_provider="fake", llm_second_provider=second, llm_routing="rules")
    assert isinstance(create_provider(settings), FakeProvider)
    assert create_second_provider(settings) is None


@pytest.mark.parametrize(
    ("main", "second", "main_class", "second_class"),
    [
        ("gemini", "groq", GeminiProvider, GroqProvider),
        ("groq", "gemini", GroqProvider, GeminiProvider),
    ],
)
def test_two_providers_with_their_own_keys(main, second, main_class, second_class) -> None:
    settings = _settings(llm_provider=main, llm_second_provider=second)
    one, two = create_provider(settings), create_second_provider(settings)
    assert (type(one), type(two)) == (main_class, second_class)
    assert one.is_external
    assert two.is_external
    for provider in (one, two):
        other = "google-key" if provider.name == "groq" else "groq-key"
        assert other not in str(vars(provider))


def test_wrong_second_provider_is_refused_at_startup(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match="another provider"):
        create_second_provider(_settings(llm_provider="gemini", llm_second_provider="gemini"))
    settings = _settings(llm_provider="gemini", llm_second_provider="groq", groq_api_key=None)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY.*LLM_SECOND_PROVIDER"):
        create_second_provider(settings)
    monkeypatch.setenv("LLM_ROUTING", "ai")
    with pytest.raises(ValidationError, match="llm_routing"):
        Settings()


def test_each_provider_has_its_own_prices() -> None:
    million = LLMResponse("x", input_tokens=1_000_000, output_tokens=1_000_000)
    settings = _settings(
        llm_input_price_per_million=Decimal(1),
        llm_output_price_per_million=Decimal(2),
        groq_input_price_per_million=Decimal(10),
        groq_output_price_per_million=Decimal(20),
    )
    assert estimate_cost(million, settings, "gemini") == 3
    assert estimate_cost(million, settings, "groq") == 30
    unknown = settings.model_copy(update={"groq_output_price_per_million": None})
    assert estimate_cost(million, unknown, "groq") is None


@pytest.mark.parametrize(
    ("own", "longer"), [("low", "medium"), ("medium", "high"), ("high", "high")]
)
def test_thinking_longer_is_one_level_more(own, longer) -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content.decode().lower())
        return httpx.Response(503)

    options = {"model": "m", "api_key": "k", "timeout_seconds": 5}
    options["transport"] = httpx.MockTransport(handler)
    for provider in (
        GeminiProvider(**options, thinking_level=own),
        GroqProvider(**options, reasoning_effort=own),
    ):
        for think_longer, expected in ((False, own), (True, longer)):
            with pytest.raises(LLMError):
                provider.generate(LLMRequest("rules", "question", think_longer=think_longer))
            assert f'"{expected}"' in sent.pop()


@pytest.mark.parametrize("provider_class", [GeminiProvider, GroqProvider])
@pytest.mark.parametrize(("own", "requested"), [(5, 0.2), (0.2, 5), (0.2, None)])
def test_the_shorter_time_limit_counts(provider_class, own, requested) -> None:
    async def slow(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3)
        return httpx.Response(200)

    provider = provider_class(
        model="m", api_key="k", timeout_seconds=own, transport=httpx.MockTransport(slow)
    )
    started = time.perf_counter()
    with pytest.raises(LLMError) as excinfo:
        provider.generate(LLMRequest("rules", "question", timeout_seconds=requested))
    assert excinfo.value.code == "model_timeout"
    assert time.perf_counter() - started < 1.5


# --- Through the API ------------------------------------------------------------------------------


class Model(SpyLLM):
    """A model with a name of its own that can do something while it "thinks"."""

    def __init__(self, name: str, model: str, **options) -> None:
        super().__init__(**options)
        self.name, self.model = name, model
        self.meanwhile = lambda: None

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.meanwhile()
        return super().generate(request)

    @property
    def question(self) -> str:
        """The question of the only request."""
        (request,) = self.requests
        return json.loads(request.user)["question"]


@pytest.fixture
def small(tenants) -> Model:
    return Model("small-ai", "small-1")


@pytest.fixture
def large(tenants, small, bucket):
    """Both models are in use: `small` is the main one, `large` the second."""
    large = Model("large-ai", "large-1", answer="After comparing: twenty days [1].")
    overrides = tenants.alice.http.app.dependency_overrides
    overrides[get_embedder] = WordEmbedder
    overrides[get_llm] = lambda: small
    overrides[get_second_llm] = lambda: large
    yield large
    overrides.clear()


@pytest.fixture
def rules(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "llm_routing", "rules")


@pytest.fixture
def cache(monkeypatch):
    settings = get_settings()
    assert settings.redis_url.endswith("/3"), "refusing to use a non-test Redis database"
    monkeypatch.setattr(settings, "answer_cache", "exact")
    with redis.Redis.from_url(settings.redis_url, decode_responses=True) as client:
        client.flushdb()
        yield client
        client.flushdb()


@pytest.fixture
def logs(owner_engine):
    def read() -> list[dict]:
        with owner_engine.connect() as conn:
            query = "SELECT * FROM usage_logs ORDER BY created_at"
            return [dict(row) for row in conn.execute(text(query)).mappings()]

    return read


class Chat:
    """Alice in her organization."""

    def __init__(self, tenants, monkeypatch) -> None:
        self.http = tenants.alice.http
        self.base = f"/api/v1/organizations/{tenants.org_a}"
        self._monkeypatch = monkeypatch

    def add(self, content: str = LEAVE, *, name: str = "policy.txt", allow: bool = True) -> str:
        jobs = []
        self._monkeypatch.setattr(ingestion, "send_job", lambda *job: jobs.append(job))
        files = {"file": (name, content.encode())}
        response = self.http.post(f"{self.base}/documents", files=files)
        assert response.status_code == 201, response.text
        ingestion.process_job(*jobs[0], DocumentStorage(get_settings()), WordEmbedder)
        url = f"{self.base}/documents/{response.json()['id']}"
        self.allow(url, allow)
        return url

    def allow(self, document: str, allowed: bool) -> None:
        response = self.http.put(f"{document}/external-ai", json={"allowed": allowed})
        assert response.status_code == 200

    def send(self, question: str) -> httpx.Response:
        chat = self.http.post(f"{self.base}/conversations", json={"title": "Leave"}).json()["id"]
        self.messages = f"{self.base}/conversations/{chat}/messages"
        return self.http.post(self.messages, json={"question": question})

    def ask(self, question: str) -> dict:
        response = self.send(question)
        assert response.status_code == 201, response.text
        return response.json()[1]


@pytest.fixture
def chat(tenants, large, monkeypatch) -> Chat:
    return Chat(tenants, monkeypatch)


NORMAL = {"reused": False, "fallback_from": None, "check_failed": False}
SMALL = {"provider": "small-ai", "model": "small-1"} | NORMAL
LARGE = {"provider": "large-ai", "model": "large-1"} | NORMAL


@pytest.mark.integration
@pytest.mark.parametrize("command", list(Command))
def test_a_command_adds_a_task(chat, small, large, logs, command) -> None:
    chat.add()
    answer = chat.ask(f"/{command} {TOPIC}")
    assert answer["author"] == SMALL
    assert large.requests == []  # it is only the backup
    assert small.question == TOPIC
    assert f"/{command}" not in small.everything_sent
    assert small.requests[0].system == system_prompt(command)
    (log,) = logs()
    assert (log["route_reason"], log["model"]) == (f"command:{command}", "small-1")
    # The chat keeps what was typed, and still knows the model later.
    saved = chat.http.get(chat.messages).json()
    assert [m["content"] for m in saved] == [f"/{command} {TOPIC}", answer["content"]]
    assert [m["author"] for m in saved] == [None, SMALL]


@pytest.mark.integration
def test_without_rules_the_main_model_answers_everything(chat, small, large, logs) -> None:
    chat.add()
    assert chat.ask(f"Compare the {TOPIC}")["author"] == SMALL
    assert large.requests == []
    assert logs()[0]["route_reason"] is None


@pytest.mark.integration
def test_rules_choose(chat, small, large, logs, rules) -> None:
    chat.add()
    assert chat.ask(QUESTION)["author"] == SMALL
    assert chat.ask(f"Compare the {TOPIC}")["author"] == LARGE
    assert large.question == f"Compare the {TOPIC}"
    assert large.requests[0].system == SYSTEM_PROMPT  # the special tasks are only for commands
    assert chat.ask(f"/reason {TOPIC}")["author"] == LARGE
    reasons = ["rule:simple", "rule:compare", "command:reason"]
    assert [log["route_reason"] for log in logs()] == reasons


@pytest.mark.integration
def test_commands_work_with_one_model(chat, tenants, small, large, logs) -> None:
    tenants.alice.http.app.dependency_overrides[get_second_llm] = lambda: None
    chat.add()
    assert chat.ask(f"/compare {TOPIC}")["author"] == SMALL
    assert small.requests[0].system == system_prompt(Command.COMPARE)
    assert small.requests[0].timeout_seconds == pytest.approx(45, abs=1)  # nothing is kept back

    small.error = "model_unavailable"
    assert chat.send(QUESTION).status_code == 503
    assert [log["outcome"] for log in logs()] == ["answered", "error"]


@pytest.mark.integration
def test_test_mode_sends_nothing_even_with_a_command(chat, tenants, monkeypatch) -> None:
    """The real choice of providers, with both keys and the second provider set."""
    overrides = tenants.alice.http.app.dependency_overrides
    del overrides[get_llm], overrides[get_second_llm]
    settings = get_settings()
    for name, value in (BOTH_KEYS | {"llm_second_provider": "groq"}).items():
        monkeypatch.setattr(settings, name, value)
    get_llm.cache_clear()
    get_second_llm.cache_clear()
    try:
        chat.add(allow=False)
        info = chat.http.get(f"{chat.base}/ai-info").json()
        assert (info["is_external"], info["second_provider"]) == (False, None)
        # A real provider would fail here: conftest.py lets no request leave this computer.
        answer = chat.ask(f"/summarize {TOPIC}")
        assert answer["content"].startswith("(Test mode")
        assert answer["author"]["provider"] == "fake"
    finally:
        get_llm.cache_clear()
        get_second_llm.cache_clear()


@pytest.mark.integration
@pytest.mark.parametrize("typed", ["/comapre sick leave and paid leave", "/compare"])
def test_a_mistyped_command_sends_and_stores_nothing(chat, small, large, logs, typed) -> None:
    chat.add()
    response = chat.send(typed)
    assert response.status_code == 422
    assert "/compare" in response.json()["detail"]
    assert small.requests + large.requests == []
    assert logs() == []
    assert chat.http.get(chat.messages).json() == []


@pytest.mark.integration
def test_the_page_names_both_models(chat) -> None:
    chat.add()
    chat.add(LEAVE + ". Private", name="private.txt", allow=False)
    info = chat.http.get(f"{chat.base}/ai-info").json()
    assert (info["provider"], info["model"]) == ("small-ai", "small-1")
    assert (info["second_provider"], info["second_model"]) == ("large-ai", "large-1")
    assert (info["searchable_documents"], info["excluded_documents"]) == (1, 1)
    assert info["commands"] == ["compare", "summarize", "reason"]


# --- The backup -----------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize("code", ["model_quota_exceeded", "model_timeout", "model_unavailable"])
def test_the_other_model_gets_one_try(chat, small, large, logs, code) -> None:
    chat.add()
    small.error = code
    answer = chat.ask(QUESTION)
    assert answer["author"] == LARGE | {"fallback_from": "small-1"}
    assert (len(small.requests), len(large.requests)) == (1, 1)
    assert small.requests[0].user == large.requests[0].user

    failed, answered = logs()
    assert (failed["outcome"], failed["error_code"], failed["model"]) == ("error", code, "small-1")
    assert (answered["outcome"], answered["model"]) == ("answered", "large-1")
    assert (failed["fallback_from"], answered["fallback_from"]) == (None, "small-1")
    assert failed["request_id"] == answered["request_id"] is not None
    assert (failed["prompt_tokens"], answered["prompt_tokens"]) == (None, 1000)


@pytest.mark.integration
def test_the_backup_gets_the_passages_that_were_found_already(
    chat, small, large, monkeypatch
) -> None:
    searches = []

    def counting(*args, **kwargs):
        searches.append(args)
        return search(*args, **kwargs)

    monkeypatch.setattr("app.services.chat.search", counting)
    chat.add()
    small.error = "model_timeout"
    chat.ask(QUESTION)
    assert len(small.requests) == len(large.requests) == 1
    assert len(searches) == 1


@pytest.mark.integration
def test_the_dashboard_counts_a_question_with_two_tries_once(chat, small) -> None:
    """With rows that the app wrote itself, so that both sides agree on how they belong together."""
    chat.add()
    chat.ask(QUESTION)
    small.error = "model_timeout"
    chat.ask(QUESTION)
    stats = chat.http.get(f"{chat.base}/analytics").json()
    assert stats["real_ai"]["outcomes"] == {"answered": 2, "not_found": 0, "failed": 0}
    assert stats["real_ai"]["backup"] == {"questions": 1, "answered": 1}
    assert {m["model"]: (m["requests"], m["failed"]) for m in stats["models"]} == {
        "small-1": (2, 1),
        "large-1": (1, 0),
    }


@pytest.mark.integration
def test_the_backup_of_a_command_keeps_the_task(chat, small, large, logs) -> None:
    chat.add()
    small.error = "model_quota_exceeded"
    assert chat.ask(f"/reason {TOPIC}")["author"] == LARGE | {"fallback_from": "small-1"}
    assert large.requests[0].system == system_prompt(Command.REASON)
    assert [log["route_reason"] for log in logs()] == ["command:reason"] * 2


@pytest.mark.integration
@pytest.mark.parametrize(
    "code",
    ["model_declined", "model_incomplete", "model_misconfigured", "model_request_too_large"],
)
def test_no_backup_if_the_model_was_available(chat, small, large, logs, code) -> None:
    chat.add()
    small.error = code
    response = chat.send(QUESTION)
    assert (response.status_code, response.json()["code"]) == (503, code)
    assert large.requests == []
    assert len(logs()) == 1


@pytest.mark.integration
@pytest.mark.parametrize("answer", ["Twenty days.", "Twenty days [7].", "Twenty days [1-2]."])
def test_no_backup_after_a_rejected_citation(chat, small, large, logs, answer) -> None:
    chat.add()
    small.answer = answer
    response = chat.send(QUESTION)
    assert response.json()["code"] == "model_unverified"
    assert "Twenty" not in response.text
    assert large.requests == []
    assert [log["error_code"] for log in logs()] == ["model_unverified"]


@pytest.mark.integration
def test_not_found_is_an_answer_and_no_reason_for_the_backup(chat, small, large) -> None:
    chat.add()
    small.answer = "NOT_FOUND"
    answer = chat.ask(QUESTION)
    assert "could not find" in answer["content"]
    assert answer["author"] is None
    assert large.requests == []


@pytest.mark.integration
@pytest.mark.parametrize(
    ("answer", "error", "code"),
    [
        ("x", "model_unavailable", "model_unavailable"),
        ("Twenty days [9].", None, "model_unverified"),
    ],
)
def test_if_the_backup_fails_too_there_is_no_third_try(
    chat, small, large, logs, answer, error, code
) -> None:
    chat.add()
    small.error = "model_quota_exceeded"
    large.answer, large.error = answer, error
    response = chat.send(QUESTION)
    assert (response.status_code, response.json()["code"]) == (503, code)
    assert (len(small.requests), len(large.requests)) == (1, 1)
    assert [log["error_code"] for log in logs()] == ["model_quota_exceeded", code]
    assert chat.http.get(chat.messages).json() == []


@pytest.mark.integration
def test_both_tries_share_the_time(chat, small, large, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "llm_timeout_seconds", 3)
    chat.add()
    small.error = "model_timeout"
    small.meanwhile = lambda: time.sleep(1)
    chat.ask(QUESTION)
    assert small.requests[0].timeout_seconds == pytest.approx(2, abs=0.1)  # a third is kept back
    assert 1 < large.requests[0].timeout_seconds <= 2  # what is left of the 3 seconds


@pytest.mark.integration
def test_consent_withdrawn_during_the_first_try(chat, small, large, logs) -> None:
    document = chat.add()
    small.error = "model_unavailable"
    small.meanwhile = lambda: chat.allow(document, False)
    answer = chat.ask(QUESTION)
    assert (answer["content"], answer["author"]) == (NOTHING_ALLOWED_ANSWER, None)
    assert large.requests == []  # neither the text nor the question
    assert [log["outcome"] for log in logs()] == ["error", "no_evidence"]
    assert logs()[1]["retrieved"] == []


@pytest.mark.integration
@pytest.mark.parametrize("change", ["withdrawn", "deleted"])
def test_the_backup_gets_only_what_is_left(chat, small, large, change) -> None:
    secret = chat.add(LEAVE + ". SECRET", name="secret.txt")
    chat.add(LEAVE + ". Public", name="public.txt")

    def meanwhile() -> None:
        if change == "deleted":
            assert chat.http.delete(secret).status_code == 204
        else:
            chat.allow(secret, False)

    small.error, small.meanwhile = "model_timeout", meanwhile
    answer = chat.ask(QUESTION)
    assert "SECRET" in small.everything_sent  # it was still allowed then
    assert "SECRET" not in large.everything_sent
    assert "Public" in large.everything_sent
    assert [(c["number"], c["filename"]) for c in answer["citations"]] == [(1, "public.txt")]


@pytest.mark.integration
def test_a_local_main_model_does_not_widen_what_the_backup_gets(chat, small, large) -> None:
    """Alone, a local model may use every document. With an external backup it may not."""
    small.is_external = False
    chat.add(LEAVE + ". SECRET", name="secret.txt", allow=False)
    chat.add(LEAVE + ". Public", name="public.txt")
    small.error = "model_unavailable"
    chat.ask(QUESTION)
    assert "SECRET" not in small.everything_sent + large.everything_sent
    assert "Public" in large.everything_sent


@pytest.mark.integration
def test_with_the_real_adapters(chat, tenants, monkeypatch) -> None:
    """Both adapters chosen by the settings. Only the network is simulated."""
    sent: list[httpx.Request] = []

    def network(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.url.host != "api.groq.com":
            return httpx.Response(503)
        message = {"content": "Twenty days \u30101\u3011."}
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": message}]}
        )

    transport = httpx.MockTransport(network)
    monkeypatch.setattr("app.llm.GeminiProvider", partial(GeminiProvider, transport=transport))
    monkeypatch.setattr("app.llm.GroqProvider", partial(GroqProvider, transport=transport))
    changes = BOTH_KEYS | {"llm_provider": "gemini", "llm_second_provider": "groq"}
    for name, value in changes.items():
        monkeypatch.setattr(get_settings(), name, value)
    overrides = tenants.alice.http.app.dependency_overrides
    del overrides[get_llm], overrides[get_second_llm]
    get_llm.cache_clear()
    get_second_llm.cache_clear()
    try:
        chat.add(LEAVE + ". SECRET", name="secret.txt", allow=False)
        chat.add(LEAVE + ". Public")
        answer = chat.ask(QUESTION)
    finally:
        get_llm.cache_clear()
        get_second_llm.cache_clear()
    assert answer["content"] == "Twenty days [1]."
    assert answer["author"]["provider"] == "groq"
    google, groq = sent
    assert (google.url.host, groq.url.host) == (
        "generativelanguage.googleapis.com",
        "api.groq.com",
    )
    for request, other_key in ((google, "groq-key"), (groq, "google-key")):
        body = request.content.decode()
        assert "Public" in body
        assert "SECRET" not in body
        assert other_key not in body + str(request.headers.raw)


# --- Together with the answer cache ---------------------------------------------------------------


@pytest.mark.integration
def test_saved_answers_belong_to_one_command(chat, small, large, cache, logs) -> None:
    chat.add()
    for typed in (TOPIC, f"/summarize {TOPIC}", f"/reason {TOPIC}"):
        assert chat.ask(typed)["author"]["reused"] is False
    assert len(small.requests) == 3
    again = chat.ask(f"/SUMMARIZE  {TOPIC}")
    assert again["author"] == SMALL | {"reused": True}
    assert chat.http.get(chat.messages).json()[1]["author"]["reused"] is True
    assert len(small.requests) == 3
    assert [log["cache_result"] for log in logs()] == ["miss", "miss", "miss", "exact"]


@pytest.mark.integration
def test_an_answer_of_the_backup_is_saved_as_its_own(chat, small, large, cache, logs) -> None:
    chat.add()
    small.error = "model_quota_exceeded"
    first = chat.ask(f"/compare {TOPIC}")
    # While the main model is still not available, the backup is not asked again.
    second = chat.ask(f"/compare {TOPIC}")
    assert len(large.requests) == 1
    assert second["content"] == first["content"]
    assert second["author"] == LARGE | {"reused": True, "fallback_from": "small-1"}

    # But once it is back, it answers itself.
    small.error = None
    assert chat.ask(f"/compare {TOPIC}")["author"] == SMALL


@pytest.mark.integration
def test_nothing_is_saved_if_a_document_changes_during_the_first_try(
    chat, small, large, cache
) -> None:
    small.error = "model_unavailable"
    chat.add()
    small.meanwhile = lambda: chat.add(LEAVE + ". Even more", name="new.txt")
    assert chat.ask(QUESTION)["author"]["model"] == "large-1"
    assert cache.keys("answers:*") == []


@pytest.mark.integration
def test_answers_without_a_log_have_no_author(chat, owner_engine) -> None:
    """For example those from before this feature."""
    chat.add()
    chat.ask(QUESTION)
    with owner_engine.begin() as conn:
        conn.execute(text("DELETE FROM usage_logs"))
    question, answer = chat.http.get(chat.messages).json()
    assert (question["author"], answer["author"]) == (None, None)
    assert answer["content"] == "Twenty days [1]."


@pytest.mark.integration
def test_the_backup_does_not_reuse_an_answer_from_before_a_change(
    chat, small, large, cache
) -> None:
    chat.add()
    small.error = "model_unavailable"
    chat.ask(f"/compare {TOPIC}")  # answered and saved by the backup
    small.meanwhile = lambda: chat.add(LEAVE + ". Even more", name="new.txt")
    assert chat.ask(f"/compare {TOPIC}")["author"]["reused"] is False
    assert len(large.requests) == 2
