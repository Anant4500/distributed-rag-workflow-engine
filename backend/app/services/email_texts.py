"""What the emails say, and how they look.

Anybody can create an organization, choose its name, and invite any address. So a name could be used
to send people a message or a link in our name. It is shown only as text, and not at all if it looks
like an address.
"""

import html
import re
from dataclasses import dataclass
from datetime import datetime

from app.models import Color, EmailKind

APP_NAME = "Evidoc"  # the website has it in frontend/src/brand.ts

# As in frontend/src/index.css. A test of the website compares them.
COLORS = {
    None: "#3b4454",  # slate, for everything that belongs to no organization
    Color.GREEN: "#1d6b48",
    Color.BLUE: "#2358a6",
    Color.BERRY: "#7d2350",
    Color.OCHRE: "#96600f",
    Color.TEAL: "#0f6a73",
    Color.VIOLET: "#5b3fa0",
    Color.RUST: "#ad4418",
    Color.OLIVE: "#5a681c",
}

_LOOKS_LIKE_A_LINK = re.compile(r"://|www\.|@|[^\s.]\.[^\W\d_]{2,}", re.IGNORECASE)
_LONGEST_NAME = 60


@dataclass(frozen=True)
class Text:
    subject: str
    title: str
    before: str  # the button
    button: str | None
    after: list[str]


def safe_name(name: str) -> str:
    """The name of an organization, as it may appear in an email."""
    plain = " ".join("".join(c if c.isprintable() else " " for c in name).split())
    if not plain or _LOOKS_LIKE_A_LINK.search(plain):
        return "An organization"
    return plain if len(plain) <= _LONGEST_NAME else plain[: _LONGEST_NAME - 1].rstrip() + "…"


def text_for(kind: EmailKind, organization: str | None = None, now: datetime | None = None) -> Text:
    name = safe_name(organization or "")
    in_a_sentence = "an organization" if name == "An organization" else name
    if kind is EmailKind.PASSWORD_RESET:
        return Text(
            f"Choose a new password for {APP_NAME}",
            "Choose a new password",
            "Somebody asked for a new password for this address. If it was you, use this link:",
            "Choose a new password",
            [
                "It works once, for 30 minutes.",
                "If it was not you, you can ignore this email. Your password stays the same.",
            ],
        )
    if kind is EmailKind.CONFIRM_ADDRESS:
        return Text(
            f"Confirm your email address for {APP_NAME}",
            "Confirm your email address",
            f"Somebody created an {APP_NAME} account with this address. If it was you, please "
            "confirm that the address is yours:",
            "Confirm my address",
            [
                "The link works for 24 hours. You sign in to your account to confirm it.",
                "If it was not you, you can ignore this email.",
            ],
        )
    if kind is EmailKind.PASSWORD_CHANGED:
        when = f"{now:%d %B %Y at %H:%M} UTC".lstrip("0") if now else "today"
        return Text(
            f"Your {APP_NAME} password was changed",
            "Your password was changed",
            f"The password of your account was changed on {when}. All other browsers and devices "
            "were signed out. If it was you, there is nothing to do. If it was not you, choose a "
            "new password right away:",
            "I did not do this",
            [],
        )
    if kind is EmailKind.INVITATION:
        return Text(
            f"{name} invites you to {APP_NAME}",
            f"{name} invites you",
            f"In {APP_NAME} you ask questions about the documents of {in_a_sentence}, and every "
            "answer shows where it comes from.",
            "Open the invitation",
            [
                "The link works once, for 7 days. You also need the organization ID. You get it "
                "from the person who invites you, and never in the same email.",
                "If you do not know who invites you, you can ignore this email.",
            ],
        )
    if kind is EmailKind.REQUEST_ACCEPTED:
        return Text(
            f"You can use {in_a_sentence} in {APP_NAME} now",
            "Your request was accepted",
            f"You are now a member of {in_a_sentence}.",
            f"Open {APP_NAME}",
            [],
        )
    return Text(
        f"Your request to join {in_a_sentence}",
        "Your request was not accepted",
        f"An owner or admin of {in_a_sentence} did not accept your request to join. If you think "
        "that this is a mistake, please talk to them. You can ask again after one day.",
        None,
        [],
    )


def as_plain(text: Text, link: str | None) -> str:
    parts = [text.title, text.before]
    if text.button and link:
        parts.append(f"{text.button}:\n{link}")
    return "\n\n".join([*parts, *text.after, f"{APP_NAME}"]) + "\n"


def as_html(text: Text, link: str | None, color: Color | None) -> str:
    """Tables and styles inside the elements: many mail programs ignore everything else."""
    brand, escape = COLORS[color], html.escape
    paragraph = '<p style="margin:0 0 16px;font-size:16px;line-height:1.5;color:#1f2430">'
    small = '<p style="margin:0 0 10px;font-size:14px;line-height:1.5;color:#5a6172">'
    body = f"{paragraph}{escape(text.before)}</p>"
    if text.button and link:
        body += (
            f'<p style="margin:24px 0"><a href="{escape(link)}" style="display:inline-block;'
            f"padding:14px 24px;border-radius:12px;background:{brand};color:#ffffff;"
            f'font-size:16px;font-weight:600;text-decoration:none">{escape(text.button)}</a></p>'
            f"{small}Does the button not work? Copy this address into your browser:<br>"
            f'<span style="word-break:break-all">{escape(link)}</span></p>'
        )
    body += "".join(f"{small}{escape(sentence)}</p>" for sentence in text.after)
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width"><title>{escape(text.subject)}</title>'
        f'</head><body style="margin:0;padding:0;background:#ffffff;font-family:Arial,sans-serif">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
        f'<tr><td style="background:{brand};padding:18px 24px;color:#ffffff;font-size:18px;'
        f'font-weight:700">{APP_NAME}</td></tr>'
        f'<tr><td style="padding:28px 24px"><div style="max-width:520px">'
        f'<h1 style="margin:0 0 16px;font-size:24px;line-height:1.2;color:#1f2430">'
        f"{escape(text.title)}</h1>{body}</div></td></tr></table></body></html>"
    )
