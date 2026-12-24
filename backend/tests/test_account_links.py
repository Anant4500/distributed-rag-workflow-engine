"""Links in emails about an account. See ADR 0017."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.redis_client import create_redis_client
from app.main import create_app
from app.services import account_links
from tests.conftest import PASSWORD, secret_in

pytestmark = pytest.mark.integration

AUTH = "/api/v1/auth"
NEW = "another-long-password"


@pytest.fixture
def sql(owner_engine):
    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def alice(new_user, mailbox, sql):
    """Somebody who has registered and confirmed the address."""
    user = new_user("alice")
    (message,) = mailbox.deliver()
    assert _confirm(user, secret_in(message)).status_code == 200
    return user


@pytest.fixture
def visitor():
    """Another browser, where nobody is signed in."""
    return TestClient(create_app())


def _forget(http, email: str):
    return http.post(f"{AUTH}/password/forgot", json={"email": email})


def _look_up(http, secret: str):
    return http.post(f"{AUTH}/password/link", json={"secret": secret})


def _reset(http, secret: str, password: str = NEW):
    body = {"secret": secret, "new_password": password}
    return http.post(f"{AUTH}/password/reset", json=body)


def _sign_in(http, email: str, password: str) -> int:
    body = {"email": email, "password": password}
    return http.post(f"{AUTH}/login", json=body).status_code


@pytest.fixture
def link(alice, visitor, mailbox):
    """The secret of a fresh link for Alice."""

    def ask() -> str:
        assert _forget(visitor, alice.email).status_code == 204
        (message,) = mailbox.deliver()
        assert message["Subject"] == "Choose a new password for Evidoc"
        return secret_in(message)

    return ask


class TestForgotPassword:
    def test_the_whole_way(self, alice, visitor, mailbox, link) -> None:
        secret = link()
        assert _look_up(visitor, secret).json() == {"email": alice.email}
        answer = _reset(visitor, secret)
        assert (answer.status_code, answer.json()) == (200, {"email": alice.email})
        assert "set-cookie" not in answer.headers  # they sign in with the new one
        assert _sign_in(visitor, alice.email, PASSWORD) == 401
        assert _sign_in(visitor, alice.email, NEW) == 200
        (notice,) = mailbox.deliver()
        assert notice["To"] == alice.email
        assert notice["Subject"] == "Your Evidoc password was changed"

    def test_a_link_works_once(self, visitor, alice, link) -> None:
        secret = link()
        assert _reset(visitor, secret).status_code == 200
        again = _reset(visitor, secret, "yet-another-password")
        assert (again.status_code, again.json()["code"]) == (404, "link_not_found")
        assert _look_up(visitor, secret).status_code == 404
        assert _sign_in(visitor, alice.email, NEW) == 200

    def test_a_newer_link_replaces_it(self, visitor, link) -> None:
        old, new = link(), link()
        assert _reset(visitor, old).json()["code"] == "link_not_found"
        assert _reset(visitor, new).status_code == 200

    def test_it_expires(self, visitor, alice, link, sql) -> None:
        secret = link()
        (left,) = sql("SELECT expires_at - now() AS time FROM account_links")
        assert 29 * 60 < left["time"].total_seconds() <= 30 * 60
        sql("UPDATE account_links SET expires_at = now() - interval '1 second'")
        for answer in (_look_up(visitor, secret), _reset(visitor, secret)):
            assert (answer.status_code, answer.json()["code"]) == (409, "link_expired")
        assert _sign_in(visitor, alice.email, PASSWORD) == 200

    def test_all_sessions_end(self, alice, visitor, link) -> None:
        """Also that of somebody who knew the old password."""
        assert alice.http.post(f"{AUTH}/refresh").status_code == 200
        assert _reset(visitor, link()).status_code == 200
        assert alice.http.post(f"{AUTH}/refresh").status_code == 401

    def test_two_at_the_same_moment(self, alice, link) -> None:
        secret, app = link(), alice.http.app
        start = threading.Barrier(6)

        def use(number: int) -> int:
            http = TestClient(app)
            start.wait()
            return _reset(http, secret, f"password-number-{number}").status_code

        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(use, range(6)))
        assert sorted(codes) == [200, 404, 404, 404, 404, 404]
        winner = codes.index(200)
        assert _sign_in(TestClient(app), alice.email, f"password-number-{winner}") == 200

    def test_a_short_password_does_not_use_it_up(self, visitor, link) -> None:
        secret = link()
        assert _reset(visitor, secret, "short").status_code == 422
        assert _reset(visitor, secret).status_code == 200

    @pytest.mark.parametrize("secret", ["", "x", "x" * 43, "x" * 201])
    def test_invented_links(self, visitor, alice, secret) -> None:
        for answer in (_look_up(visitor, secret), _reset(visitor, secret)):
            assert answer.status_code in (404, 422)

    def test_nobody_learns_who_has_an_account(self, alice, visitor, mailbox, sql) -> None:
        known, unknown = _forget(visitor, "Alice@Example.com"), _forget(visitor, "x@example.com")
        assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
        assert dict(known.headers).keys() == dict(unknown.headers).keys()
        assert [message["To"] for message in mailbox.deliver()] == [alice.email]

    def test_the_answer_comes_first(self, alice, monkeypatch) -> None:
        """What is done only for known addresses must not take time before the answer."""
        order = []
        monkeypatch.setattr(
            account_links, "request_password_reset", lambda email: order.append("work")
        )

        async def send(message):
            order.append(message["type"])

        import anyio

        async def call() -> None:
            body = b'{"email": "alice@example.com"}'
            sent = False

            async def receive():
                nonlocal sent
                if sent:
                    await anyio.sleep_forever()
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": f"{AUTH}/password/forgot",
                "raw_path": f"{AUTH}/password/forgot".encode(),
                "query_string": b"",
                "root_path": "",
                "headers": [(b"content-type", b"application/json"), (b"host", b"test")],
                "client": ("127.0.0.1", 1),
                "server": ("test", 80),
            }
            await create_app()(scope, receive, send)

        anyio.run(call)
        assert order.index("http.response.body") < order.index("work")

    def test_blocked_people_get_nothing(self, alice, visitor, mailbox, sql, link) -> None:
        secret = link()
        sql("UPDATE users SET is_active = false")
        assert _reset(visitor, secret).status_code == 404
        assert _forget(visitor, alice.email).status_code == 204
        assert sql("SELECT * FROM emails WHERE status = 'queued'") == []
        assert mailbox.deliver() == []

    def test_the_link_is_only_for_passwords(self, alice, visitor, link, sql) -> None:
        secret = link()
        assert sql("UPDATE account_links SET purpose = 'confirm_address'") == 1
        assert _reset(visitor, secret).json()["code"] == "link_not_found"

    def test_reading_the_email_proves_the_address(self, alice, visitor, link, sql) -> None:
        sql("UPDATE users SET email_confirmed_at = NULL")
        assert _reset(visitor, link()).status_code == 200
        (row,) = sql("SELECT email_confirmed_at FROM users")
        assert row["email_confirmed_at"] is not None

    def test_without_emails_the_page_says_so(self, alice, visitor, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "email_delivery", "off")
        answer = _forget(visitor, alice.email)
        assert (answer.status_code, answer.json()["code"]) == (409, "emails_off")

    def test_changing_the_password_in_the_app_is_reported(self, alice, mailbox) -> None:
        body = {"current_password": PASSWORD, "new_password": NEW}
        assert alice.http.post(f"{AUTH}/password", json=body).status_code == 200
        (notice,) = mailbox.deliver()
        assert notice["Subject"] == "Your Evidoc password was changed"
        assert NEW not in str(notice)


def _confirm(user, secret: str):
    return user.http.post(f"{AUTH}/email/confirm", json={"secret": secret})


def _must_confirm(user) -> bool:
    return user.http.get("/api/v1/users/me").json()["must_confirm_email"]


class TestConfirmingAnAddress:
    @pytest.fixture
    def nina(self, new_user, mailbox):
        """Registered a moment ago. Returns her and the secret from the email."""
        user = new_user("nina")
        (message,) = mailbox.deliver()
        assert (message["To"], message["Subject"]) == (
            user.email,
            "Confirm your email address for Evidoc",
        )
        return user, secret_in(message)

    def test_the_whole_way(self, nina) -> None:
        user, secret = nina
        assert _must_confirm(user)
        organization = {"name": "Harbor Labs"}
        refused = user.http.post("/api/v1/organizations", json=organization)
        assert (refused.status_code, refused.json()["code"]) == (403, "email_not_confirmed")
        asked = user.http.post(
            "/api/v1/join-requests", json={"organization_code": "ACME-7K3P-9QXM"}
        )
        assert (asked.status_code, asked.json()["code"]) == (403, "email_not_confirmed")

        confirmed = _confirm(user, secret)
        assert confirmed.status_code == 200
        assert confirmed.json()["must_confirm_email"] is False
        assert not _must_confirm(user)
        assert user.http.post("/api/v1/organizations", json=organization).status_code == 201

    def test_a_link_opened_twice_is_fine(self, nina) -> None:
        user, secret = nina
        assert _confirm(user, secret).status_code == 200
        assert _confirm(user, secret).status_code == 200

    def test_a_stranger_who_used_my_address_gains_nothing(self, nina, new_user, mailbox) -> None:
        """Somebody registers with Sara's address. She gets the email and opens the link, but she is
        not signed in to that account, so it stays unconfirmed."""
        stranger, secret = nina
        sara = new_user("sara")
        assert (
            TestClient(create_app())
            .post(f"{AUTH}/email/confirm", json={"secret": secret})
            .status_code
            == 401
        )
        refused = _confirm(sara, secret)
        assert (refused.status_code, refused.json()["code"]) == (403, "wrong_account")
        assert "nina" not in refused.text
        assert _must_confirm(stranger)
        assert _must_confirm(sara)

    def test_the_real_owner_can_take_the_account(self, nina, visitor, mailbox) -> None:
        """Whoever reads the mailbox chooses a new password, and the stranger is signed out."""
        stranger, _secret = nina
        assert _forget(visitor, stranger.email).status_code == 204
        (message,) = mailbox.deliver()
        assert _reset(visitor, secret_in(message)).status_code == 200
        assert _sign_in(visitor, stranger.email, PASSWORD) == 401
        assert stranger.http.post(f"{AUTH}/refresh").status_code == 401

    def test_send_it_again(self, nina, mailbox) -> None:
        user, old = nina
        assert user.http.post(f"{AUTH}/email/send-link").status_code == 204
        (message,) = mailbox.deliver()
        assert _confirm(user, old).json()["code"] == "link_not_found"
        assert _confirm(user, secret_in(message)).status_code == 200
        again = user.http.post(f"{AUTH}/email/send-link")
        assert (again.status_code, again.json()["code"]) == (409, "already_confirmed")

    def test_confirmed_meanwhile(self, nina, mailbox) -> None:
        """Asked for a second link, and then used the first one."""
        user, secret = nina
        assert user.http.post(f"{AUTH}/email/send-link").status_code == 204
        assert _confirm(user, secret).status_code == 200
        assert mailbox.deliver() == []

    def test_a_password_link_confirms_nothing(self, nina, visitor, mailbox) -> None:
        user, _secret = nina
        _forget(visitor, user.email)
        (message,) = mailbox.deliver()
        assert _confirm(user, secret_in(message)).json()["code"] == "link_not_found"

    def test_it_expires_after_a_day(self, nina, sql) -> None:
        user, secret = nina
        (left,) = sql("SELECT expires_at - now() AS time FROM account_links")
        assert 23.9 * 3600 < left["time"].total_seconds() <= 24 * 3600
        sql("UPDATE account_links SET expires_at = now()")
        assert _confirm(user, secret).json()["code"] == "link_expired"
        assert _must_confirm(user)

    def test_without_emails_nobody_has_to_confirm(self, nina, monkeypatch) -> None:
        user, _secret = nina
        monkeypatch.setattr(get_settings(), "email_delivery", "off")
        assert not _must_confirm(user)
        assert user.http.post("/api/v1/organizations", json={"name": "Labs"}).status_code == 201

    def test_everything_else_works_before(self, nina) -> None:
        user, _secret = nina
        assert _sign_in(user.http, user.email, PASSWORD) == 200
        assert user.http.patch("/api/v1/users/me", json={"name": "Nina N."}).status_code == 200
        assert user.http.get("/api/v1/organizations").json() == []


class TestLimits:
    @pytest.fixture(autouse=True)
    def limited(self, alice, monkeypatch):
        create_redis_client(get_settings()).flushdb()
        monkeypatch.setattr(get_settings(), "rate_limits", "on")
        yield
        create_redis_client(get_settings()).flushdb()

    def test_a_mailbox_cannot_be_flooded(self, visitor, alice, mailbox) -> None:
        codes = [_forget(visitor, alice.email).status_code for _ in range(4)]
        assert codes == [204, 204, 204, 429]
        assert _forget(visitor, alice.email.upper()).status_code == 429
        assert len(mailbox.deliver()) == 3
        # The same for an address without an account, so that the limit tells nothing either.
        assert [_forget(visitor, "x@example.com").status_code for _ in range(4)] == codes

    def test_nor_many_mailboxes(self, visitor, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "limit_password_emails_per_address", 5)
        codes = [_forget(visitor, f"user{n}@example.com").status_code for n in range(6)]
        assert codes == [204] * 5 + [429]

    def test_guessing_links(self, visitor, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "limit_account_links_per_hour", 3)
        codes = [_look_up(visitor, "guess").status_code, _reset(visitor, "guess").status_code]
        codes += [_reset(visitor, "guess").status_code, _look_up(visitor, "guess").status_code]
        assert codes == [404, 404, 404, 429]

    def test_the_new_password_works_after_five_wrong_ones(self, visitor, alice, link) -> None:
        for _ in range(5):
            assert _sign_in(visitor, alice.email, "what-was-it-again") == 401
        assert _sign_in(visitor, alice.email, PASSWORD) == 429
        assert _reset(visitor, link()).status_code == 200
        assert _sign_in(visitor, alice.email, NEW) == 200

    def test_a_wrong_link_does_not_lift_the_block(self, visitor, alice) -> None:
        for _ in range(5):
            _sign_in(visitor, alice.email, "what-was-it-again")
        _reset(visitor, "guess")
        assert _sign_in(visitor, alice.email, PASSWORD) == 429
