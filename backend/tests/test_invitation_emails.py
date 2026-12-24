"""Invitations and decisions that the app sends by email. See ADR 0017."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.services.mailer import MailerError
from tests.conftest import PASSWORD, secret_in

pytestmark = pytest.mark.integration


@pytest.fixture
def sql(owner_engine):
    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def owner(new_user, mailbox, sql):
    """The owner of an organization, whose address is confirmed."""
    user = new_user("owner")
    _confirm_all(sql)
    user.org = user.create_org("Acme Corp")
    mailbox.deliver()
    return user


def _confirm_all(sql) -> None:
    sql("UPDATE users SET email_confirmed_at = now()")


def _url(user) -> str:
    return f"/api/v1/organizations/{user.org}"


def _invite(user, *emails: str, role: str = "member", by_email: bool = True):
    body = {"emails": emails, "role": role, "send_by_email": by_email}
    return user.http.post(f"{_url(user)}/invitations", json=body)


def _list(user) -> dict[str, str | None]:
    answer = user.http.get(f"{_url(user)}/invitations").json()
    return {invitation["email"]: invitation["email_status"] for invitation in answer}


def _register(app, secret: str, code: str, name: str = "Erin"):
    body = {"secret": secret, "organization_code": code, "name": name, "password": PASSWORD}
    return TestClient(app).post("/api/v1/invitations/register", json=body)


class TestInvitations:
    def test_the_whole_way(self, owner, mailbox) -> None:
        (result,) = _invite(owner, "Erin <erin@example.com>").json()
        assert result == {
            "email": "erin@example.com",
            "result": "invited",
            "secret": None,  # nobody but Erin gets the link, not even the owner
            "sent_by_email": True,
        }
        assert _list(owner) == {"erin@example.com": "queued"}
        (message,) = mailbox.deliver()
        assert message["To"] == "erin@example.com"
        assert message["Subject"] == "Acme Corp invites you to Evidoc"
        assert _list(owner) == {"erin@example.com": "sent"}

        joined = _register(owner.http.app, secret_in(message), owner.join_code(owner.org))
        assert joined.status_code == 201, joined.text
        # Only this mailbox had the link, so there is nothing left to confirm.
        assert joined.json()["user"]["must_confirm_email"] is False
        assert mailbox.deliver() == []

    def test_the_organization_id_is_not_in_it(self, owner, mailbox) -> None:
        _invite(owner, "erin@example.com")
        (message,) = mailbox.deliver()
        code = owner.join_code(owner.org)
        assert code not in message.as_string()
        assert code.split("-")[1] not in message.as_string()
        # And the link alone is not enough, as always.
        assert _register(owner.http.app, secret_in(message), "ACME-AAAA-AAAA").status_code == 422

    def test_a_copied_link_proves_no_address(self, owner, mailbox) -> None:
        (result,) = _invite(owner, "erin@example.com", by_email=False).json()
        assert (result["sent_by_email"], mailbox.deliver()) == (False, [])
        assert _list(owner) == {"erin@example.com": None}
        joined = _register(owner.http.app, result["secret"], owner.join_code(owner.org))
        assert joined.status_code == 201
        assert joined.json()["user"]["must_confirm_email"] is True
        (message,) = mailbox.deliver()
        assert message["Subject"] == "Confirm your email address for Evidoc"

    def test_somebody_with_an_unconfirmed_account(self, owner, new_user, mailbox) -> None:
        dave = new_user("dave")
        mailbox.deliver()
        _invite(owner, dave.email)
        (message,) = mailbox.deliver()
        assert dave.accept(secret_in(message), owner.join_code(owner.org)).status_code == 201
        assert dave.http.get("/api/v1/users/me").json()["must_confirm_email"] is False

    def test_a_new_link_by_hand_replaces_a_waiting_email(self, owner, mailbox, sql) -> None:
        """Otherwise the email would come later, and break the link that was copied."""
        _invite(owner, "erin@example.com")
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        link = owner.http.post(f"{_url(owner)}/invitations/{invitation['id']}/new-link").json()
        assert _list(owner) == {"erin@example.com": None}
        assert mailbox.deliver() == []
        assert sql("SELECT error_code FROM emails WHERE kind = 'invitation'") == [
            {"error_code": "not_needed"}
        ]
        joined = _register(owner.http.app, link["secret"], owner.join_code(owner.org))
        assert joined.json()["user"]["must_confirm_email"] is True

    def test_a_new_link_by_email_replaces_the_old_one(self, owner, mailbox) -> None:
        _invite(owner, "erin@example.com")
        (first,) = mailbox.deliver()
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        again = owner.http.post(f"{_url(owner)}/invitations/{invitation['id']}/send")
        assert (again.status_code, again.json()["secret"]) == (200, None)
        assert _list(owner) == {"erin@example.com": "queued"}
        (second,) = mailbox.deliver()
        code = owner.join_code(owner.org)
        assert _register(owner.http.app, secret_in(first), code).status_code == 404
        assert _register(owner.http.app, secret_in(second), code).status_code == 201

    def test_a_canceled_invitation_is_not_sent(self, owner, mailbox) -> None:
        _invite(owner, "erin@example.com")
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        url = f"{_url(owner)}/invitations/{invitation['id']}"
        assert owner.http.delete(url).status_code == 204
        assert mailbox.deliver() == []

    def test_the_page_says_that_it_failed(self, owner, mailbox) -> None:
        _invite(owner, "erin@example.com")
        mailbox.error = MailerError("address_refused", try_again=False)
        mailbox.deliver()
        assert _list(owner) == {"erin@example.com": "failed"}

    def test_the_time_begins_when_it_is_sent(self, owner, mailbox, sql) -> None:
        _invite(owner, "erin@example.com")
        sql("UPDATE invitations SET expires_at = now() - interval '1 day', failed_attempts = 5")
        (message,) = mailbox.deliver()
        (row,) = sql("SELECT expires_at - now() AS left, failed_attempts FROM invitations")
        assert round(row["left"].total_seconds() / 86400, 1) == 7.0
        assert row["failed_attempts"] == 0
        assert (
            _register(owner.http.app, secret_in(message), owner.join_code(owner.org)).status_code
            == 201
        )

    def test_a_removed_admin_invites_nobody(self, owner, new_user, mailbox, sql) -> None:
        admin = new_user("admin")
        _confirm_all(sql)
        owner.add_member(owner.org, admin.email, "admin")
        admin.org = owner.org
        mailbox.deliver()
        assert _invite(admin, "erin@example.com").status_code == 201
        owner.http.delete(f"{_url(owner)}/members/{admin.id}")
        assert mailbox.deliver() == []

    def test_only_with_a_confirmed_address(self, owner, mailbox, sql) -> None:
        sql("UPDATE users SET email_confirmed_at = NULL")
        refused = _invite(owner, "erin@example.com")
        assert (refused.status_code, refused.json()["code"]) == (403, "email_not_confirmed")
        assert _invite(owner, "erin@example.com", by_email=False).status_code == 201
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        send = owner.http.post(f"{_url(owner)}/invitations/{invitation['id']}/send")
        assert send.json()["code"] == "email_not_confirmed"
        assert mailbox.deliver() == []

    def test_without_emails(self, owner, monkeypatch) -> None:
        assert owner.http.get(f"{_url(owner)}/joining").json()["can_send_emails"] is True
        monkeypatch.setattr(get_settings(), "email_delivery", "off")
        assert owner.http.get(f"{_url(owner)}/joining").json()["can_send_emails"] is False
        assert _invite(owner, "erin@example.com").json()["code"] == "emails_off"
        (result,) = _invite(owner, "erin@example.com", by_email=False).json()
        assert result["secret"]

    def test_an_admin_cannot_send_the_link_of_another_admin(
        self, owner, new_user, mailbox, sql
    ) -> None:
        admin = new_user("admin")
        _confirm_all(sql)
        owner.add_member(owner.org, admin.email, "admin")
        admin.org = owner.org
        mailbox.deliver()
        _invite(owner, "erin@example.com", role="admin")
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        send = admin.http.post(f"{_url(owner)}/invitations/{invitation['id']}/send")
        assert send.status_code == 403
        assert _invite(admin, "erin@example.com").json()[0]["result"] == "already_invited"


class TestDailyNumber:
    @pytest.fixture(autouse=True)
    def three(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "emails_per_organization_per_day", 3)

    def test_the_others_get_a_link_to_copy(self, owner, mailbox) -> None:
        addresses = [f"user{n}@example.com" for n in range(5)]
        results = _invite(owner, *addresses, "not an address").json()
        assert [r["sent_by_email"] for r in results] == [True, True, True, False, False, False]
        assert [bool(r["secret"]) for r in results] == [False, False, False, True, True, False]
        assert [message["To"] for message in mailbox.deliver()] == addresses[:3]

    def test_canceling_gives_nothing_back(self, owner, mailbox) -> None:
        """Otherwise an organization could write to strangers without end."""
        _invite(owner, *(f"user{n}@example.com" for n in range(3)))
        for invitation in owner.http.get(f"{_url(owner)}/invitations").json():
            owner.http.delete(f"{_url(owner)}/invitations/{invitation['id']}")
        (result,) = _invite(owner, "erin@example.com").json()
        assert result["sent_by_email"] is False
        (invitation,) = owner.http.get(f"{_url(owner)}/invitations").json()
        refused = owner.http.post(f"{_url(owner)}/invitations/{invitation['id']}/send")
        assert (refused.status_code, refused.json()["code"]) == (409, "too_many_emails")

    def test_tomorrow_it_works_again(self, owner, mailbox, sql) -> None:
        _invite(owner, *(f"user{n}@example.com" for n in range(3)))
        sql("UPDATE emails SET created_at = now() - interval '25 hours'")
        assert _invite(owner, "erin@example.com").json()[0]["sent_by_email"] is True

    def test_many_at_the_same_moment(self, owner) -> None:
        start = threading.Barrier(6)

        def invite(number: int) -> bool:
            start.wait()
            return _invite(owner, f"user{number}@example.com").json()[0]["sent_by_email"]

        with ThreadPoolExecutor(6) as pool:
            assert sum(pool.map(invite, range(6))) == 3

    def test_each_organization_has_its_own(self, owner, new_user, mailbox, sql) -> None:
        _invite(owner, *(f"user{n}@example.com" for n in range(3)))
        bob = new_user("bob")
        _confirm_all(sql)
        bob.org = bob.create_org("Bobs Company")
        assert _invite(bob, "erin@example.com").json()[0]["sent_by_email"] is True


class TestDecisions:
    @pytest.fixture
    def waiting(self, owner, new_user, mailbox, sql):
        """Ask to join as this person. Returns the ID of the request."""

        def ask(name: str):
            person = new_user(name)
            _confirm_all(sql)
            mailbox.deliver()
            code = {"organization_code": owner.join_code(owner.org)}
            return person, person.http.post("/api/v1/join-requests", json=code).json()["id"]

        return ask

    @staticmethod
    def _decide(owner, accept: bool, *ids: str) -> int:
        url = f"{_url(owner)}/join-requests/decide"
        return owner.http.post(url, json={"request_ids": ids, "accept": accept}).json()["decided"]

    @pytest.mark.parametrize(
        ("accept", "subject"),
        [
            (True, "You can use Acme Corp in Evidoc now"),
            (False, "Your request to join Acme Corp"),
        ],
    )
    def test_people_are_told(self, owner, waiting, mailbox, accept, subject) -> None:
        person, request = waiting("dave")
        assert self._decide(owner, accept, request) == 1
        (message,) = mailbox.deliver()
        assert (message["To"], message["Subject"]) == (person.email, subject)
        assert self._decide(owner, accept, request) == 0  # decided already
        assert mailbox.deliver() == []

    def test_an_unconfirmed_address_gets_nothing(self, owner, waiting, mailbox, sql) -> None:
        """It may belong to somebody who never asked."""
        _person, request = waiting("dave")
        sql("UPDATE users SET email_confirmed_at = NULL")
        assert self._decide(owner, True, request) == 1
        assert mailbox.deliver() == []

    def test_deciding_works_when_no_more_emails_are_allowed(
        self, owner, waiting, mailbox, monkeypatch
    ) -> None:
        requests = [waiting(name)[1] for name in ("dave", "erin", "frank")]
        monkeypatch.setattr(get_settings(), "emails_per_organization_per_day", 2)
        assert self._decide(owner, True, *requests) == 3
        assert len(mailbox.deliver()) == 2


def test_notices_about_a_password_are_limited(owner, mailbox, sql) -> None:
    """Changing a password again and again must not use up the emails of everybody."""
    passwords = [PASSWORD, *(f"password-number-{n}" for n in range(5))]
    for old, new in zip(passwords, passwords[1:], strict=False):
        body = {"current_password": old, "new_password": new}
        assert owner.http.post("/api/v1/auth/password", json=body).status_code == 200
    assert len(mailbox.deliver()) == 3
    sql("UPDATE users SET email_confirmed_at = NULL")
    sql("DELETE FROM emails")
    body = {"current_password": passwords[-1], "new_password": "one-more-password"}
    assert owner.http.post("/api/v1/auth/password", json=body).status_code == 200
    assert mailbox.deliver() == []
