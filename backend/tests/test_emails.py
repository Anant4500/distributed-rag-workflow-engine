"""Sending emails: the list, the retries, the mail server and what the emails say. See ADR 0017."""

import logging
import smtplib
import socketserver
import threading
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.redis_client import create_redis_client
from app.db.session import get_sessionmaker, set_tenant_context, tenant_session
from app.models import Color, Email, EmailKind
from app.security.tokens import hash_secret
from app.services import emails
from app.services.email_texts import COLORS, as_html, as_plain, safe_name, text_for
from app.services.emails import queue_email, send_email, sweep_emails
from app.services.mailer import MailerError, SmtpMailer
from app.services.rate_limits import get_rate_limiter
from tests.conftest import link_in, secret_in

TEMPORARY = MailerError("not_reachable", try_again=True)
PERMANENT = MailerError("address_refused", try_again=False)


@pytest.fixture
def sql(owner_engine):
    """Run SQL as the owner of the tables, who sees everything."""

    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def ask(new_user, mailbox, sql):
    """Queue an email about an account. Returns its ID and the person."""
    alice = new_user("alice")
    # Registering has asked to confirm the address. These tests begin after that.
    sql("DELETE FROM emails")
    sql("UPDATE users SET email_confirmed_at = now()")

    def queue(kind: EmailKind = EmailKind.PASSWORD_RESET) -> tuple[UUID, UUID]:
        with get_sessionmaker()() as db:
            set_tenant_context(db, user_id=alice.id, organization_id=None)
            email = queue_email(db, kind, alice.email, user_id=alice.id)
            db.commit()
            return email.id, alice.id

    return queue


def _send(ids: tuple[UUID, UUID], mailer) -> None:
    send_email(*ids, None, mailer=mailer, limits=get_rate_limiter())


def _row(sql, email_id: UUID) -> dict:
    (row,) = sql("SELECT *, due_at - now() AS wait FROM emails WHERE id = :id", id=email_id)
    return row


# --- The list and the worker ----------------------------------------------------------------------


@pytest.mark.integration
class TestSending:
    def test_an_email_is_sent_once(self, ask, mailbox, sql) -> None:
        ids = ask()
        assert _row(sql, ids[0])["status"] == "queued"
        assert mailbox.messages == []  # nothing is sent while somebody waits for a page
        _send(ids, mailbox)
        _send(ids, mailbox)  # the same message arrives a second time
        assert len(mailbox.messages) == 1
        row = _row(sql, ids[0])
        assert (row["status"], row["attempts"], row["error_code"]) == ("sent", 1, None)
        assert row["sent_at"] is not None

    def test_a_working_link_is_stored_nowhere(self, ask, mailbox, sql, caplog) -> None:
        ids = ask()
        with caplog.at_level(logging.DEBUG):
            _send(ids, mailbox)
        secret = secret_in(mailbox.messages[0])
        assert len(secret) > 40
        stored = str(sql("SELECT * FROM emails")) + str(sql("SELECT * FROM account_links"))
        assert hash_secret(secret) in stored
        assert secret not in stored
        # The log says what happened, but not to whom.
        records = " ".join(str(vars(record)) for record in caplog.records)
        assert "email sent" in records
        assert secret not in records
        assert "alice@example.com" not in records

    def test_each_email_has_a_new_link(self, ask, mailbox, sql) -> None:
        _send(ask(), mailbox)
        _send(ask(), mailbox)
        first, second = (hash_secret(secret_in(message)) for message in mailbox.messages)
        assert first != second
        assert [row["token_hash"] for row in sql("SELECT * FROM account_links")] == [second]

    def test_temporary_failures_are_tried_again_with_growing_pauses(
        self, ask, mailbox, sql, caplog
    ) -> None:
        ids = ask()
        mailbox.error = TEMPORARY
        waits = []
        for _ in range(4):
            _send(ids, mailbox)
            row = _row(sql, ids[0])
            assert (row["status"], row["error_code"]) == ("queued", "not_reachable")
            waits.append(row["wait"].total_seconds())
        assert [round(wait / 30 / 4**n) for n, wait in enumerate(waits)] == [1, 1, 1, 1]
        _send(ids, mailbox)
        row = _row(sql, ids[0])
        assert (row["status"], row["attempts"]) == ("failed", 5)
        assert "alice@example.com" not in caplog.text

    def test_it_arrives_after_the_mail_server_is_back(self, ask, mailbox, sql) -> None:
        ids = ask()
        mailbox.error = TEMPORARY
        _send(ids, mailbox)
        mailbox.error = None
        _send(ids, mailbox)
        assert len(mailbox.messages) == 1
        row = _row(sql, ids[0])
        assert (row["status"], row["attempts"], row["error_code"]) == ("sent", 2, None)

    def test_an_address_that_does_not_exist_is_not_tried_again(self, ask, mailbox, sql) -> None:
        ids = ask()
        mailbox.error = PERMANENT
        _send(ids, mailbox)
        row = _row(sql, ids[0])
        assert (row["status"], row["error_code"], row["attempts"]) == (
            "failed",
            "address_refused",
            1,
        )

    def test_something_unexpected_is_tried_again_and_not_logged(
        self, ask, mailbox, sql, caplog
    ) -> None:
        ids = ask()
        mailbox.error = ValueError("secret detail about alice@example.com")
        _send(ids, mailbox)
        assert _row(sql, ids[0])["status"] == "queued"
        records = " ".join(str(vars(record)) for record in caplog.records)
        assert "ValueError" in records
        assert "secret detail" not in records

    def test_a_lost_message_is_sent_again(self, ask, mailbox, sql, monkeypatch) -> None:
        ids = ask()
        sent = []
        monkeypatch.setattr(emails, "_tell_worker", lambda rows: sent.extend(rows) or len(sent))
        assert sweep_emails() == 0  # not yet: the message may still be on its way
        sql("UPDATE emails SET due_at = now() - interval '1 second'")
        assert sweep_emails() == 1
        assert tuple(sent[0]) == (*ids, None)
        assert sweep_emails() == 1  # the same list: nothing is due again so soon

    def test_a_dead_worker_is_replaced_and_may_not_come_back(self, ask, mailbox, sql) -> None:
        ids = ask()

        class Frozen:
            """While this worker sleeps, the sweep gives the email to another one."""

            def send(self, message):
                sql("UPDATE emails SET due_at = now() - interval '1 second'")
                sweep_emails()
                _send(ids, mailbox)
                assert _row(sql, ids[0])["status"] == "sent"
                raise TEMPORARY  # and now it wakes up, with bad news

        _send(ids, Frozen())
        row = _row(sql, ids[0])
        assert (row["status"], row["attempts"], row["error_code"]) == ("sent", 2, None)
        assert len(mailbox.messages) == 1

    def test_an_email_that_keeps_killing_workers_is_given_up(self, ask, mailbox, sql) -> None:
        ids = ask()
        sql("UPDATE emails SET attempts = 5")
        _send(ids, mailbox)
        row = _row(sql, ids[0])
        assert (row["status"], row["error_code"]) == ("failed", "gave_up")
        assert mailbox.messages == []

    @pytest.mark.parametrize(
        ("kind", "hours"), [(EmailKind.PASSWORD_RESET, 1), (EmailKind.CONFIRM_ADDRESS, 24)]
    )
    def test_too_late(self, ask, mailbox, sql, kind, hours) -> None:
        sql("UPDATE users SET email_confirmed_at = NULL")
        early, late = ask(kind), ask(kind)
        change = (
            "UPDATE emails SET created_at = now() - make_interval(mins => :mins) WHERE id = :id"
        )
        sql(change, mins=hours * 60 - 5, id=early[0])
        sql(change, mins=hours * 60 + 5, id=late[0])
        _send(early, mailbox)
        _send(late, mailbox)
        assert _row(sql, early[0])["status"] == "sent"
        assert _row(sql, late[0])["error_code"] == "too_late"
        assert len(mailbox.messages) == 1

    def test_not_to_somebody_who_was_blocked_meanwhile(self, ask, mailbox, sql) -> None:
        ids = ask()
        sql("UPDATE users SET is_active = false")
        _send(ids, mailbox)
        assert _row(sql, ids[0])["error_code"] == "not_needed"
        assert mailbox.messages == []

    def test_nothing_is_sent_while_it_is_switched_off(self, ask, mailbox, sql, monkeypatch) -> None:
        ids = ask()
        monkeypatch.setattr(get_settings(), "email_delivery", "off")
        _send(ids, mailbox)
        assert _row(sql, ids[0])["error_code"] == "switched_off"
        with get_sessionmaker()() as db:
            assert queue_email(db, EmailKind.PASSWORD_RESET, "a@example.com") is None
        assert mailbox.messages == []

    def test_old_ones_are_forgotten(self, ask, mailbox, sql) -> None:
        old, new, waiting = ask(), ask(), ask()
        for ids in (old, new):
            _send(ids, mailbox)
        sql("UPDATE emails SET created_at = now() - interval '31 days' WHERE id <> :id", id=new[0])
        sql("UPDATE account_links SET expires_at = now() - interval '2 days'")
        sweep_emails()
        assert {row["id"] for row in sql("SELECT id FROM emails")} == {new[0], waiting[0]}
        assert sql("SELECT * FROM account_links") == []

    def test_only_its_own_person_and_organization_see_an_email(self, ask, new_user, sql) -> None:
        email_id, alice_id = ask()
        bob = new_user("bob")
        sql("UPDATE users SET email_confirmed_at = now()")
        org = bob.create_org("Bobs Company")
        count = text("SELECT count(*) FROM emails WHERE id = :id")
        with get_sessionmaker()() as db:
            assert db.scalar(count, {"id": email_id}) == 0  # nobody
            set_tenant_context(db, user_id=bob.id, organization_id=None)
            assert db.scalar(count, {"id": email_id}) == 0
            set_tenant_context(db, user_id=alice_id, organization_id=None)
            assert db.scalar(count, {"id": email_id}) == 1
        with tenant_session(UUID(org), bob.id) as db:
            assert db.scalar(count, {"id": email_id}) == 0
            # Nor can somebody make the app write to another person in their name.
            db.add(
                Email(
                    kind=EmailKind.PASSWORD_CHANGED,
                    recipient="alice@example.com",
                    user_id=alice_id,
                    due_at=datetime.now(UTC),
                )
            )
            with pytest.raises(DBAPIError, match="row-level security"):
                db.flush()

    def test_a_message_with_wrong_names_does_nothing(self, ask, mailbox, new_user) -> None:
        email_id, _alice = ask()
        bob = new_user("bob")
        mailbox.messages.clear()
        _send((email_id, bob.id), mailbox)
        _send((uuid4(), bob.id), mailbox)
        assert mailbox.messages == []


# --- The daily number -----------------------------------------------------------------------------


@pytest.fixture
def few(monkeypatch):
    """Three emails per day, of which one is kept for accounts."""
    for name, value in {
        "rate_limits": "on",
        "emails_per_day": 3,
        "emails_kept_for_accounts": 1,
    }.items():
        monkeypatch.setattr(get_settings(), name, value)
    create_redis_client(get_settings()).flushdb()
    yield
    create_redis_client(get_settings()).flushdb()


@pytest.mark.integration
class TestDailyNumber:
    def test_the_last_ones_are_kept_for_accounts(self, few) -> None:
        limits = get_rate_limiter()
        limits.email(is_urgent=False)
        limits.email(is_urgent=False)
        with pytest.raises(Exception, match="Too many emails"):
            limits.email(is_urgent=False)
        limits.email(is_urgent=True)
        with pytest.raises(Exception, match="Too many emails"):
            limits.email(is_urgent=True)

    def test_too_many_wait_and_lose_no_attempt(self, ask, few, mailbox, sql) -> None:
        sent = [ask() for _ in range(3)]
        for ids in sent:
            _send(ids, mailbox)
        late = ask()
        _send(late, mailbox)
        assert len(mailbox.messages) == 3
        row = _row(sql, late[0])
        assert (row["status"], row["attempts"]) == ("queued", 0)
        assert timedelta(hours=23) < row["wait"] <= timedelta(hours=24)

    def test_what_was_not_sent_does_not_count(self, ask, few, mailbox) -> None:
        mailbox.error = TEMPORARY
        ids = ask()
        for _ in range(4):
            _send(ids, mailbox)
        mailbox.error = None
        for _ in range(3):
            _send(ask(), mailbox)
        assert len(mailbox.messages) == 3


# --- The mail server ------------------------------------------------------------------------------


class _MailServer(socketserver.ThreadingTCPServer):
    """As much of a mail server as one email needs."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, answers: dict[str, str], extensions: tuple[str, ...] = ()) -> None:
        super().__init__(("127.0.0.1", 0), _Conversation)
        self.answers, self.extensions = answers, extensions
        self.commands: list[str] = []
        self.received: list[str] = []


class _Conversation(socketserver.StreamRequestHandler):
    server: _MailServer

    def handle(self) -> None:
        self._say("220 ready")
        while line := self.rfile.readline().decode().strip():
            self.server.commands.append(line)
            word = line.split(":")[0].split(" ")[0].upper()
            if word in self.server.answers:
                self._say(self.server.answers[word])
            elif word == "EHLO":
                lines = ["me", *self.server.extensions]
                for extension in lines[:-1]:
                    self._say(f"250-{extension}")
                self._say(f"250 {lines[-1]}")
            elif word == "DATA":
                self._say("354 go on")
                body = []
                while (part := self.rfile.readline().decode()) != ".\r\n":
                    body.append(part)
                self.server.received.append("".join(body))
                self._say(self.server.answers.get("END", "250 ok"))
            elif word == "QUIT":
                self._say("221 bye")
                return
            else:
                self._say("250 ok")

    def _say(self, line: str) -> None:
        self.wfile.write(f"{line}\r\n".encode())


@pytest.fixture
def mail_server(monkeypatch):
    servers = []

    def start(answers: dict[str, str] | None = None, *extensions: str) -> _MailServer:
        server = _MailServer(answers or {}, extensions)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        monkeypatch.setattr(get_settings(), "smtp_host", "127.0.0.1")
        monkeypatch.setattr(get_settings(), "smtp_port", server.server_address[1])
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _message() -> EmailMessage:
    message = EmailMessage()
    message["From"], message["To"] = "app@evidoc.test", "alice@example.com"
    message["Subject"] = "Hello"
    message.set_content("A text")
    return message


class TestMailServer:
    def test_an_email_arrives(self, mail_server) -> None:
        server = mail_server()
        SmtpMailer(get_settings()).send(_message())
        assert "Subject: Hello" in server.received[0]
        assert any("alice@example.com" in c for c in server.commands if c.startswith("rcpt"))
        assert not any(c.upper().startswith("AUTH") for c in server.commands)  # no password is set

    @pytest.mark.parametrize(
        ("answers", "code", "try_again"),
        [
            ({"RCPT": "550 no such person"}, "address_refused", False),
            ({"RCPT": "450 mailbox busy"}, "address_refused", True),
            ({"MAIL": "553 you may not send"}, "refused", False),
            ({"END": "451 try later"}, "refused", True),
            ({"END": "554 looks like spam"}, "refused", False),
        ],
    )
    def test_never_and_not_now_are_different(self, mail_server, answers, code, try_again) -> None:
        mail_server(answers)
        with pytest.raises(MailerError) as error:
            SmtpMailer(get_settings()).send(_message())
        assert (error.value.code, error.value.try_again) == (code, try_again)
        assert "alice" not in str(error.value)

    def test_no_mail_server(self, mail_server) -> None:
        server = mail_server()
        server.shutdown()
        server.server_close()
        with pytest.raises(MailerError) as error:
            SmtpMailer(get_settings()).send(_message())
        assert (error.value.code, error.value.try_again) == ("not_reachable", True)

    def test_a_wrong_password_can_be_corrected(self, mail_server, monkeypatch) -> None:
        server = mail_server({"AUTH": "535 wrong"}, "AUTH PLAIN")
        monkeypatch.setattr(get_settings(), "smtp_username", "resend")
        monkeypatch.setattr(get_settings(), "smtp_password", SecretStr("the-key"))
        with pytest.raises(MailerError) as error:
            SmtpMailer(get_settings()).send(_message())
        assert (error.value.code, error.value.try_again) == ("sign_in_failed", True)
        assert server.received == []

    def test_no_password_and_no_email_without_encryption(self, mail_server, monkeypatch) -> None:
        """Somebody in between could remove the offer to encrypt. Then nothing may be sent."""
        server = mail_server({}, "AUTH PLAIN")  # it does not offer STARTTLS
        monkeypatch.setattr(get_settings(), "smtp_security", "starttls")
        monkeypatch.setattr(get_settings(), "smtp_username", "resend")
        monkeypatch.setattr(get_settings(), "smtp_password", SecretStr("the-key"))
        with pytest.raises(MailerError):
            SmtpMailer(get_settings()).send(_message())
        assert server.received == []
        assert not any(c.upper().startswith("AUTH") for c in server.commands)

    @pytest.mark.parametrize("security", ["tls", "starttls"])
    def test_the_certificate_is_checked(self, monkeypatch, security) -> None:
        contexts = []

        class Fake:
            def __init__(self, *_args, context=None, **_kwargs):
                contexts.append(context)

            def starttls(self, *, context):
                contexts.append(context)

            def close(self):
                pass

        monkeypatch.setattr(smtplib, "SMTP", Fake)
        monkeypatch.setattr(smtplib, "SMTP_SSL", Fake)
        monkeypatch.setattr(get_settings(), "smtp_security", security)
        SmtpMailer(get_settings())._connect()
        (context,) = [context for context in contexts if context]
        assert context.check_hostname
        assert context.verify_mode.name == "CERT_REQUIRED"

    def test_tests_reach_no_other_mail_server(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "smtp_host", "smtp.resend.com")
        with pytest.raises(AssertionError, match=r"smtp\.resend\.com"):
            SmtpMailer(get_settings()).send(_message())


# --- What the emails say --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Acme Corp", "Acme Corp"),
        ("Acme Inc.", "Acme Inc."),
        ("St. Mary & Sons", "St. Mary & Sons"),
        ("Müller 株式会社", "Müller 株式会社"),
        ("  Acme \n\r Corp\t", "Acme Corp"),
        ("Acme\u202eCorp", "Acme Corp"),  # turns the direction of the text around
        ("You won! www.evil", "An organization"),
        ("Pay at evil.com", "An organization"),
        ("https://evil", "An organization"),
        ("write to me@evil", "An organization"),
        ("", "An organization"),
        ("x" * 100, "x" * 59 + "…"),
    ],
)
def test_the_name_of_an_organization_is_no_way_to_send_links(name, shown) -> None:
    assert safe_name(name) == shown


@pytest.mark.parametrize("kind", list(EmailKind))
def test_every_kind_has_a_text(kind) -> None:
    words = text_for(kind, "<b>Acme</b>\r\nBcc: x", datetime(2026, 12, 4, 8, 5, tzinfo=UTC))
    link = "https://app.example.com/x#secret"
    plain, html = as_plain(words, link), as_html(words, link, Color.GREEN)
    assert "\n" not in words.subject
    assert "\r" not in words.subject
    assert "<b>" not in html  # only as text
    assert (link in plain) == (f'href="{link}"' in html) == (words.button is not None)
    assert COLORS[Color.GREEN] in html
    for sentence in (words.title, words.before, *words.after):
        assert sentence in plain


def test_colors_are_known_for_every_organization() -> None:
    assert set(COLORS) == {None, *Color}


def test_an_invitation_never_contains_the_organization_id() -> None:
    words = text_for(EmailKind.INVITATION, "Acme Corp")
    text = as_plain(words, "https://app.example.com/invitation#secret")
    assert "You also need the organization ID" in text
    assert "never in the same email" in text


@pytest.mark.integration
def test_the_envelope(ask, mailbox, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "website_url", "https://app.example.com/")
    ids = ask()
    _send(ids, mailbox)
    (message,) = mailbox.messages
    assert message["To"] == "alice@example.com"
    assert message["From"] == "Evidoc <no-reply@evidoc.test>"
    assert message["Message-ID"] == f"<{ids[0]}@evidoc.test>"
    assert message["Auto-Submitted"] == "auto-generated"
    assert link_in(message).startswith("https://app.example.com/new-password#")
