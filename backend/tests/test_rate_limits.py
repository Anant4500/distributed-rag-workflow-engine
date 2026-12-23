"""How often somebody may do something. See ADR 0015."""

import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError
from app.core.redis_client import create_redis_client
from app.llm import get_llm
from app.security.dependencies import get_client_address
from app.services import ingestion
from app.services.embeddings import get_embedder
from app.services.rate_limits import DAY, Limit, RateLimiter, _words, get_rate_limiter
from tests.conftest import PASSWORD
from tests.fakes import SpyLLM, WordEmbedder

# --- Without Redis --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (1, "1 second"),
        (60, "60 seconds"),
        (61, "2 minutes"),
        (3600, "60 minutes"),
        (3601, "2 hours"),
        (DAY, "24 hours"),
    ],
)
def test_waiting_time_is_rounded_up(seconds, words) -> None:
    assert _words(seconds) == words


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("203.0.113.7", "203.0.113.7", True),
        ("203.0.113.7", "203.0.113.8", False),
        ("::ffff:203.0.113.7", "203.0.113.7", True),  # the same computer, written as IPv6
        # A home has 2^64 IPv6 addresses. Each of them must not be a new visitor.
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff:ffff:ffff:ffff", True),
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
    ],
)
def test_client_address(one, other, same) -> None:
    def address(host):
        return get_client_address(SimpleNamespace(client=SimpleNamespace(host=host)))

    assert (address(one) == address(other)) is same


def test_unknown_client_address() -> None:
    assert get_client_address(SimpleNamespace(client=None)) == "unknown"


def test_everything_goes_on_without_redis(monkeypatch, caplog) -> None:
    """Otherwise a problem with Redis would mean that nobody can sign in."""
    monkeypatch.setattr(get_settings(), "rate_limits", "on")
    nobody = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2)
    limiter = RateLimiter(nobody)
    for _ in range(3):
        attempt = limiter.count("Too many.", Limit("test", "me", 1, 60))
    limiter.forget(attempt)
    actions = [record.action for record in caplog.records if hasattr(record, "action")]
    assert actions == ["count", "count", "count", "forget"]


# --- The counting itself, with the real Redis -----------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    settings = get_settings()
    assert settings.redis_url.endswith("/3"), "refusing to empty a Redis that is not for tests"
    monkeypatch.setattr(settings, "rate_limits", "on")
    client = create_redis_client(settings)
    keys = client.keys("limits:*")
    if keys:
        client.delete(*keys)
    yield client
    client.close()


@pytest.fixture
def limiter(client) -> RateLimiter:
    return RateLimiter(client)


def _allowed(limiter, *limits) -> bool:
    try:
        limiter.count("Too many.", *limits)
    except TooManyRequestsError:
        return False
    return True


@pytest.mark.integration
class TestCounting:
    def test_exactly_as_many_as_allowed(self, limiter) -> None:
        limit = Limit("test", "me", 3, 60)
        assert [_allowed(limiter, limit) for _ in range(5)] == [True, True, True, False, False]
        assert _allowed(limiter, Limit("test", "somebody else", 3, 60))
        assert _allowed(limiter, Limit("something else", "me", 3, 60))

    def test_many_at_the_same_moment(self, limiter) -> None:
        limit = Limit("test", "me", 10, 60)
        with ThreadPoolExecutor(20) as pool:
            results = list(pool.map(lambda _: _allowed(limiter, limit), range(60)))
        assert results.count(True) == 10

    def test_the_window_slides(self, limiter, client) -> None:
        limit = Limit("test", "me", 2, 1)
        assert _allowed(limiter, limit)
        time.sleep(0.6)
        assert _allowed(limiter, limit)
        assert not _allowed(limiter, limit)
        time.sleep(0.5)  # only the first one is older than a second now
        assert _allowed(limiter, limit)
        assert not _allowed(limiter, limit)
        assert client.zcard(limit.key) == 2  # the first one is not kept for nothing

    def test_says_when_there_is_a_free_place(self, limiter, client) -> None:
        limit = Limit("test", "me", 2, 100)
        for _ in range(2):
            limiter.count("Too many.", limit)
        # Make the older one 70 seconds old: its place is free in 30.
        first, second = client.zrange(limit.key, 0, -1)
        seconds, _ = client.time()
        client.zadd(limit.key, {first: (seconds - 70) * 1000, second: seconds * 1000})
        with pytest.raises(TooManyRequestsError) as refused:
            limiter.count("Too many.", limit)
        assert 28 <= refused.value.retry_after <= 31
        # With a smaller limit since then, the younger one has to go as well.
        with pytest.raises(TooManyRequestsError) as refused:
            limiter.count("Too many.", Limit("test", "me", 1, 100))
        assert 98 <= refused.value.retry_after <= 101

    def test_a_refused_request_is_not_counted_anywhere(self, limiter, client) -> None:
        short, long = Limit("test", "me", 1, 60), Limit("test", "me", 10, 3600)
        assert _allowed(limiter, short, long)
        for _ in range(5):
            assert not _allowed(limiter, short, long)
        assert client.zcard(long.key) == 1

    def test_forgotten_requests_free_their_place(self, limiter) -> None:
        limit = Limit("test", "me", 1, 60)
        attempt = limiter.count("Too many.", limit)
        assert not _allowed(limiter, limit)
        limiter.forget(attempt)
        assert _allowed(limiter, limit)

    def test_redis_forgets_everything_by_itself(self, limiter, client) -> None:
        limit = Limit("test", "me", 5, 60)
        limiter.count("Too many.", limit)
        assert 0 < client.pttl(limit.key) <= 60_000

    def test_switched_off(self, limiter, client, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "rate_limits", "off")
        limit = Limit("test", "me", 1, 60)
        assert all(_allowed(limiter, limit) for _ in range(5))
        assert client.keys("limits:*") == []

    def test_a_damaged_key_blocks_nobody(self, limiter, client) -> None:
        limit = Limit("test", "me", 1, 60)
        client.set(limit.key, "damaged")
        assert _allowed(limiter, limit)


# --- Through the API ------------------------------------------------------------------------------


@pytest.fixture
def limited(tenants, client, monkeypatch, bucket):
    """Alice and Bob exist already, and from here on the limits are on."""
    monkeypatch.setattr(ingestion, "send_job", lambda *message: None)
    app = tenants.alice.http.app
    app.dependency_overrides.update({get_llm: SpyLLM, get_embedder: WordEmbedder})
    get_rate_limiter.cache_clear()
    yield tenants
    app.dependency_overrides.clear()


def _set(monkeypatch, **limits) -> None:
    for name, value in limits.items():
        monkeypatch.setattr(get_settings(), f"limit_{name}", value)


def _sign_in(app, email, password=PASSWORD, *, address="203.0.113.7", headers=None):
    http = TestClient(app, client=(address, 50000))
    body = {"email": email, "password": password}
    return http.post("/api/v1/auth/login", json=body, headers=headers)


def _is_refused(response, words: str) -> bool:
    if response.status_code != 429:
        return False
    body = response.json()
    assert body["code"] == "too_many_requests"
    assert body["detail"].startswith(f"{words} Please try again in ")
    assert int(response.headers["Retry-After"]) >= 1
    return True


@pytest.mark.integration
class TestSignIn:
    WORDS = "Too many wrong sign-in attempts."

    def test_guessing_a_password(self, limited) -> None:
        app = limited.alice.http.app
        for _ in range(5):
            assert _sign_in(app, "alice@example.com", "wrong").status_code == 401
        assert _is_refused(_sign_in(app, "alice@example.com", "wrong"), self.WORDS)
        # Not even the right password: the answer must not tell that it was right.
        assert _is_refused(_sign_in(app, "ALICE@example.com"), self.WORDS)
        # Other accounts from there, and the owner at another address, are not locked out.
        assert _sign_in(app, "bob@example.com").status_code == 200
        assert _sign_in(app, "alice@example.com", address="203.0.113.8").status_code == 200

    def test_unknown_accounts_behave_the_same(self, limited) -> None:
        app = limited.alice.http.app
        codes = [_sign_in(app, "nobody@example.com", "wrong").status_code for _ in range(6)]
        assert codes == [401] * 5 + [429]

    def test_guessing_many_accounts(self, limited, monkeypatch) -> None:
        _set(monkeypatch, failed_sign_ins_per_address=8)
        app = limited.alice.http.app
        for number in range(8):
            assert _sign_in(app, f"person{number}@example.com", "wrong").status_code == 401
        assert _is_refused(_sign_in(app, "alice@example.com", "wrong"), self.WORDS)
        assert _sign_in(app, "alice@example.com", address="203.0.113.8").status_code == 200

    def test_many_guesses_at_the_same_moment(self, limited) -> None:
        app = limited.alice.http.app
        with ThreadPoolExecutor(12) as pool:
            codes = list(
                pool.map(
                    lambda _: _sign_in(app, "alice@example.com", "wrong").status_code, range(12)
                )
            )
        assert (codes.count(401), codes.count(429)) == (5, 7)

    def test_right_passwords_do_not_count(self, limited) -> None:
        app = limited.alice.http.app
        assert {_sign_in(app, "alice@example.com").status_code for _ in range(12)} == {200}

    def test_an_invented_address_does_not_help(self, limited) -> None:
        app = limited.alice.http.app
        codes = [
            _sign_in(
                app,
                "alice@example.com",
                "wrong",
                headers={"X-Forwarded-For": f"198.51.100.{n}", "X-Real-IP": f"198.51.100.{n}"},
            ).status_code
            for n in range(6)
        ]
        assert codes == [401] * 5 + [429]

    def test_new_accounts(self, limited) -> None:
        app = limited.alice.http.app

        def register(name, address="203.0.113.7"):
            http = TestClient(app, client=(address, 50000))
            body = {"name": name, "email": f"{name}@example.com", "password": PASSWORD}
            return http.post("/api/v1/auth/register", json=body)

        # "Already exists" counts too: otherwise anybody could look up who has an account.
        codes = [register(n).status_code for n in ("one", "alice", "bob", "two", "three")]
        assert codes == [201, 409, 409, 201, 201]
        assert _is_refused(register("four"), "Too many new accounts.")
        assert register("four", "203.0.113.8").status_code == 201

    def test_guessing_through_a_password_change(self, limited) -> None:
        """Somebody at an unlocked computer must not try passwords there without a limit."""
        alice, body = limited.alice, {"current_password": "wrong", "new_password": "x" * 12}
        codes = [alice.http.post("/api/v1/auth/password", json=body).status_code for _ in range(6)]
        assert codes == [403] * 5 + [429]

    def test_invitation_links(self, limited, monkeypatch) -> None:
        _set(monkeypatch, invitation_links_per_hour=3)
        app = limited.alice.http.app

        def use(path, address="203.0.113.7", **body):
            http = TestClient(app, client=(address, 50000))
            return http.post(f"/api/v1/invitations/{path}", json={"secret": "x"} | body)

        person = {"name": "Erin", "password": PASSWORD, "organization_code": "x"}
        assert [use("look-up").status_code for _ in range(2)] == [404, 404]
        assert use("register", **person).status_code == 404
        assert _is_refused(use("look-up"), "Too many tries.")
        assert _is_refused(use("register", **person), "Too many tries.")
        assert use("look-up", "203.0.113.8").status_code == 404

    def test_redis_contains_no_names(self, limited, client) -> None:
        _sign_in(limited.alice.http.app, "alice@example.com", "wrong")
        (*keys,) = client.keys("limits:*")
        assert len(keys) == 2
        everything = "".join(keys + [value for key in keys for value in client.zrange(key, 0, -1)])
        assert "alice" not in everything
        assert "203.0.113.7" not in everything


@pytest.mark.integration
class TestSignedIn:
    def test_questions(self, limited, monkeypatch) -> None:
        _set(monkeypatch, questions_per_minute=2)
        alice, bob = limited.alice, limited.bob

        def ask(user, org, question="Is there a rule?"):
            chats = f"/api/v1/organizations/{org}/conversations"
            chat = user.http.post(chats, json={"title": "Chat"}).json()["id"]
            return user.http.post(f"{chats}/{chat}/messages", json={"question": question})

        second_org = alice.create_org("Second")
        assert ask(alice, limited.org_a, "").status_code == 422  # not a question, so not counted
        assert ask(alice, limited.org_a).status_code == 201
        assert ask(alice, second_org).status_code == 201
        # The limit is for the person: another organization does not help.
        assert _is_refused(ask(alice, limited.org_a), "Too many questions.")
        assert _is_refused(ask(alice, second_org), "Too many questions.")
        assert ask(bob, limited.org_b).status_code == 201

    def test_questions_per_day(self, limited, client, monkeypatch) -> None:
        _set(monkeypatch, questions_per_minute=2, questions_per_day=3)
        limiter = RateLimiter(client)
        limiter.question(limited.alice.id)
        limiter.question(limited.alice.id)
        client.delete(Limit("question", str(limited.alice.id), 2, 60).key)  # a minute later
        limiter.question(limited.alice.id)
        with pytest.raises(TooManyRequestsError, match="try again in 24 hours"):
            limiter.question(limited.alice.id)

    def test_uploads_and_processing_again(self, limited, monkeypatch, owner_engine) -> None:
        _set(monkeypatch, uploads_per_hour=2)
        alice, url = limited.alice, f"/api/v1/organizations/{limited.org_a}/documents"

        def upload(text):
            return alice.http.post(url, files={"file": ("a.txt", text)})

        first = upload(b"one")
        assert first.status_code == 201
        again = f"{url}/{first.json()['id']}/retry"
        assert alice.http.post(again).status_code == 409  # still waiting, but it was a try
        assert _is_refused(upload(b"two"), "Too many uploads.")
        assert _is_refused(alice.http.post(again), "Too many uploads.")
        assert len(alice.http.get(url).json()["items"]) == 1  # reading is not limited

    @pytest.mark.parametrize("kind", ["summarize", "compare", "report"])
    def test_workflows(self, limited, monkeypatch, kind) -> None:
        _set(monkeypatch, workflows_per_hour=1)
        body = {
            "summarize": {"document_id": str(uuid4())},
            "compare": {"document_ids": [str(uuid4()), str(uuid4())]},
            "report": {"topic": "leave"},
        }[kind]
        url = f"/api/v1/organizations/{limited.org_a}/workflows/{kind}/runs"
        assert limited.alice.http.post(url, json=body).status_code in (201, 404)
        assert _is_refused(limited.alice.http.post(url, json=body), "Too many workflows.")

    def test_asking_to_join(self, limited, monkeypatch) -> None:
        """Wrong IDs count as well. Otherwise somebody could try many of them."""
        _set(monkeypatch, join_requests_per_hour=2)

        def ask(user):
            body = {"organization_code": "ACME-AAAA-AAAA"}
            return user.http.post("/api/v1/join-requests", json=body)

        assert [ask(limited.alice).status_code for _ in range(2)] == [404, 404]
        assert _is_refused(ask(limited.alice), "Too many tries.")
        assert ask(limited.bob).status_code == 404
        # Many accounts at one address do not help either.
        _set(monkeypatch, join_requests_per_address=3)
        assert _is_refused(ask(limited.bob), "Too many tries.")

    def test_inviting(self, limited, monkeypatch) -> None:
        _set(monkeypatch, invites_per_hour=2)
        alice, org = limited.alice, limited.org_a
        assert alice.invite(org, "erin@example.com").status_code == 201
        url = f"/api/v1/organizations/{org}/invitations"
        link = f"{url}/{alice.http.get(url).json()[0]['id']}/new-link"
        assert alice.http.post(link).status_code == 200
        assert _is_refused(alice.http.post(link), "Too many invitations.")
        assert _is_refused(alice.invite(org, "frank@example.com"), "Too many invitations.")

    def test_new_organizations(self, limited, monkeypatch) -> None:
        """Each one has its own budgets, so more of them would mean more of everything."""
        _set(monkeypatch, new_organizations_per_day=2)
        url = "/api/v1/organizations"
        codes = [limited.alice.http.post(url, json={"name": f"Org {n}"}) for n in range(3)]
        assert [response.status_code for response in codes] == [201, 201, 429]
        assert _is_refused(codes[2], "Too many new organizations.")

    def test_outsiders_do_not_use_up_anything(self, limited, client) -> None:
        url = f"/api/v1/organizations/{limited.org_a}/workflows/report/runs"
        assert limited.bob.http.post(url, json={"topic": "leave"}).status_code == 404
        assert client.keys("limits:*") == []
