"""Commands such as "/compare", and which model gets a question. See ADR 0011.

Fixed rules, no AI: they are free, instant, and give the same result every time. They look at words
and not at the meaning, so they are sometimes wrong. That is not dangerous: both models get the same
passages, and both answers must pass the same citation check.
"""

import enum
import re
from dataclasses import dataclass

from app.core.errors import UnprocessableError
from app.llm import LLMProvider


class Command(enum.StrEnum):
    COMPARE = "compare"
    SUMMARIZE = "summarize"
    REASON = "reason"


# A first word that starts with "/". "/api/users returns what?" is a question, not a command.
_COMMAND = re.compile(r"/([^\s/]*)(?=\s|$)")
_COMMANDS = ", ".join(f"/{command}" for command in Command)


def split_command(text: str) -> tuple[Command | None, str]:
    """Take the command off, so that it is neither searched for nor sent to the model."""
    match = _COMMAND.match(text)
    if not match:
        return None, text
    name = match[1].lower().removesuffix(":")
    if name not in set(Command):
        raise UnprocessableError(
            "unknown_command", f'There is no command "/{match[1][:30]}". You can use {_COMMANDS}.'
        )
    question = text[match.end() :].strip()
    if not question:
        raise UnprocessableError(
            "command_without_question", f"Please write a question or topic after /{name}."
        )
    return Command(name), question


# The first rule that fits gives the kind of question. If none fits, it is "simple".
_QUESTION_WORD = r"(?:who|whom|whose|what|when|where|why|how|which)"
_RULES = [
    (
        "compare",
        r"\b(?:compar(?:e|es|ed|ing|isons?)|versus|vs|differences?|differs?|similarit(?:y|ies))\b",
    ),
    (
        "summarize",
        r"\b(?:summari[sz](?:e|es|ed|ing)|summar(?:y|ies)|overview|key takeaways"
        r"|(?:main|key|most important) points)\b",
    ),
    (
        "reasoning",
        r"\b(?:why|how come|explain|explains|reasons? (?:for|behind)|pros and cons"
        r"|advantages?|disadvantages?|trade-?offs?|recommend(?:ed|ation|ations)?|evaluate|assess"
        r"|analy[sz]e|justify|implications?|better|worse)\b",
    ),
    # "What is it? Who pays?" or "What is it and who pays?"
    ("multi_part", rf"\w\s*\?.*\w\s*\?|\b{_QUESTION_WORD}\b.*\band {_QUESTION_WORD}\b"),
]
_KINDS = [(kind, re.compile(words, re.IGNORECASE | re.DOTALL)) for kind, words in _RULES]


def kind_of(question: str) -> str:
    return next((kind for kind, words in _KINDS if words.search(question)), "simple")


@dataclass(frozen=True)
class Route:
    model: LLMProvider
    backup: LLMProvider | None  # gets one try if `model` is busy, too slow or down
    reason: str | None  # for the usage log. None: nothing was chosen


def choose_model(
    command: Command | None,
    question: str,
    main: LLMProvider,
    second: LLMProvider | None,
    *,
    use_rules: bool,
) -> Route:
    """`main` answers everything, and `second` is its backup.

    Only with `use_rules` does the second model get the harder questions, and `main` is the backup.
    """
    reason, is_hard = None, False
    if command:
        reason, is_hard = f"command:{command}", True
    elif second and use_rules:
        kind = kind_of(question)
        reason, is_hard = f"rule:{kind}", kind != "simple"
    if second and use_rules and is_hard:
        return Route(second, main, reason)
    return Route(main, second, reason)
