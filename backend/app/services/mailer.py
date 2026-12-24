"""Hands one email to a mail server, over SMTP.

Every mail service understands SMTP. So the test mailbox on a developer's computer and a real
service such as Resend differ only in the settings.
"""

import smtplib
import ssl
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings

TIMEOUT_SECONDS = 10  # for each step of the conversation with the mail server


class MailerError(Exception):
    """It was not sent. `code` is safe to store: no address and no answer of a server is in it."""

    def __init__(self, code: str, *, try_again: bool) -> None:
        super().__init__(code)
        self.code = code
        self.try_again = try_again


class Mailer(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Return if the mail server has accepted it, otherwise raise `MailerError`."""


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        try:
            with self._connect() as server:
                server.send_message(message)
        except smtplib.SMTPAuthenticationError as exc:
            # Our settings are wrong, and not this email. It can be sent once they are corrected.
            raise MailerError("sign_in_failed", try_again=True) from exc
        except smtplib.SMTPNotSupportedError as exc:
            # For example an address with characters that this server does not know.
            raise MailerError("not_supported", try_again=False) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _text in exc.recipients.values()]
            raise MailerError("address_refused", try_again=_is_temporary(codes)) from exc
        except smtplib.SMTPResponseException as exc:
            raise MailerError("refused", try_again=_is_temporary([exc.smtp_code])) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise MailerError("not_reachable", try_again=True) from exc

    def _connect(self) -> smtplib.SMTP:
        settings = self._settings
        where = (settings.smtp_host, settings.smtp_port)
        if settings.smtp_security == "tls":
            server = smtplib.SMTP_SSL(
                *where, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
            )
        else:
            server = smtplib.SMTP(*where, timeout=TIMEOUT_SECONDS)
        try:
            if settings.smtp_security == "starttls":
                # Raises if the server does not offer it. Never go on without encryption.
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        except BaseException:
            server.close()
            raise
        return server


def _is_temporary(codes: list[int]) -> bool:
    """Mail servers answer with 4xx for "not now", and with 5xx for "never"."""
    return all(400 <= code < 500 for code in codes)


@lru_cache
def get_mailer() -> Mailer:
    return SmtpMailer(get_settings())
