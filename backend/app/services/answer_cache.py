"""Reuses verified answers, so that a repeated question needs no model. See ADR 0010.

Redis has no row-level security, so this module keeps tenants apart by itself:

- Every organization has its own two Redis keys. The ID comes from the checked membership.
- Every entry also names its organization and `version`, and both are compared before use.
- The caller then looks up the cited passages in PostgreSQL, where row-level security applies.

`version` stands for everything an answer depends on: the searchable documents and the settings. If
one of them changes, the version changes, and older entries can no longer be found.

Nothing here may fail a question: if Redis is down or an entry is damaged, it is answered as usual.
"""

import base64
import binascii
import hashlib
import json
import logging
import math
import re
import struct
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from uuid import UUID

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import Settings, get_settings
from app.models import CacheResult
from app.services.claim_check import CHECK_PROMPT
from app.services.grounding import system_prompt
from app.services.routing import Command

logger = logging.getLogger(__name__)

# What a damaged entry can raise while it is read.
_DAMAGED = (ValueError, KeyError, TypeError, AttributeError, struct.error, binascii.Error)

# --- Comparing questions --------------------------------------------------------------------------

# Similar vectors do not prove the same meaning: "Who can approve it?" and "Who cannot approve it?"
# reach 0.93. So these words must be the same in both questions. A needless difference only costs
# one more call to the model, but a missing one would give a wrong answer.
_DECISIVE = """
no not never none nobody nothing neither nor cannot without except excluding excluded unless only
zero one two three four five six seven eight nine ten eleven twelve hundred thousand million
billion half double twice once
first second third next previous before after since until earliest latest oldest newest
more less fewer over under above below longest shortest increase decrease increased decreased
hire fire hired fired allowed forbidden prohibited
required optional include exclude internal external unpaid
"""
# Different words for the same thing count as equal.
_SAME = {
    "not": "cannot",
    "start": "begin",
    "end": "finish",
    "maximum": "max most highest largest biggest",
    "minimum": "min least lowest smallest",
}
_MEANING = {word: word for word in _DECISIVE.split()} | {
    word: name for name, words in _SAME.items() for word in (name, *words.split())
}
# "Who approved it?" and "When was it approved?" are similar, but ask for different things.
_ASKS = re.compile(r"\b(who|whom|whose|when|where|why|how (?:long|many|much|often))\b")
_CAUSE = re.compile(r"\b(why|causes?|caused|reasons?)\b")
# Words that do not say what a question is about.
_FILLERS = """
a an the this that these those there here it its is are was were be been being am do does did done
have has had can could may might must should shall will would i me my we us our you your they
their them he she his her of in on at to for from by with about into and or if as so than then
what which who whom whose when where why how many much long often high please tell explain list
show give describe number amount total step way process need get length entitled
"""
_FILLER = frozenset(_FILLERS.split())
_WORD = re.compile(r"[a-z0-9]+(?:[-./:,'][a-z0-9]+)*")
_MAX_SEMANTIC_LENGTH = 300  # in a long question, one different word hardly changes the vector


def normalize(question: str) -> str:
    """The same question, whatever its capitals, spaces and final punctuation."""
    text = unicodedata.normalize("NFC", question).casefold()
    return " ".join(text.split()).rstrip(" .?!")


def decisive_parts(question: str) -> dict[str, Any]:
    """What `compatible` compares. Stored with each answer instead of the question."""
    text = normalize(question).replace("\u2019", "'")
    words = _WORD.findall(re.sub(r"n't\b", " not", text.replace("can't", "can not")))
    asks = _ASKS.search(text)
    content = {word.removesuffix("s") for word in words if word not in _FILLER}
    return {
        # Hashed, so that Redis does not hold the words of a question.
        "content": sorted(hashlib.sha256(w.encode()).hexdigest()[:12] for w in content - _FILLER),
        # In their order, because "from 2024 to 2025" is not "from 2025 to 2024".
        "numbers": [word for word in words if any(character.isdigit() for character in word)],
        "words": sorted(filter(None, (_MEANING.get(w) or _MEANING.get(w[:-1]) for w in words))),
        "cause": bool(_CAUSE.search(text)),
        "asks": "who" if asks and asks[1].startswith("who") else asks and asks[1],
    }


def compatible(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """False if two questions probably differ, however similar their vectors are."""
    mine, theirs = set(one["content"]), set(other["content"])
    if mine < theirs or theirs < mine:
        return False  # one has an additional detail: "expenses" and "travel expenses"
    return (
        one["numbers"] == other["numbers"]
        and one["words"] == other["words"]
        and one["cause"] == other["cause"]
        # Many questions name nothing special: "What is the price?" may equal "How much is it?".
        and (not one["asks"] or not other["asks"] or one["asks"] == other["asks"])
    )


def _comparable_by_meaning(question: str) -> bool:
    """The default embedding model knows only English. It can give the same vector to different
    questions in another alphabet, and the words above would not be recognized either."""
    text = question.replace("\u2019", "'")
    return len(text) <= _MAX_SEMANTIC_LENGTH and text.isascii()


def _unit(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(x * x for x in vector))
    if not length or not math.isfinite(length):
        raise ValueError("not a direction")
    return [x / length for x in vector]


def _pack(vector: list[float]) -> str:
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode()


def _unpack(text: str) -> tuple[float, ...]:
    data = base64.b64decode(text, validate=True)
    return struct.unpack(f"<{len(data) // 4}f", data)


# --- The cache ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SavedAnswer:
    text: str
    # As in `Message.citations`: IDs only. The passages stay in PostgreSQL.
    citations: list[dict[str, Any]]


@dataclass(frozen=True)
class Lookup:
    result: CacheResult | None  # None: switched off
    answer: SavedAnswer | None = None
    similarity: float | None = None


def answer_version(
    documents: str,
    llm_name: str,
    llm_model: str,
    settings: Settings,
    command: Command | None = None,
) -> str:
    """One value for everything an answer depends on besides the question."""
    parts = [
        documents,
        llm_name,
        llm_model,
        settings.llm_thinking_level,
        settings.groq_reasoning_effort,
        system_prompt(command),  # so an answer to /summarize is reused only for /summarize
        CHECK_PROMPT if settings.answer_check == "on" else None,
        settings.embedding_model,
        settings.retrieval_mode,
        settings.retrieval_top_k,
        settings.retrieval_candidates,
        settings.retrieval_rrf_k,
        settings.retrieval_min_similarity,
    ]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


class AnswerCache:
    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    @staticmethod
    def _keys(organization_id: UUID) -> tuple[str, str]:
        """The questions are kept apart from the answers, because all of them are read to compare.

        A question is stored as a hash and a vector, never as text.
        """
        return f"answers:{organization_id}:questions", f"answers:{organization_id}:texts"

    def find(
        self,
        organization_id: UUID,
        version: str,
        question: str,
        embed: Callable[[], list[float]],
    ) -> Lookup:
        """Look for an answer to the same question. `embed` is called only if it is needed."""
        settings = get_settings()
        if settings.answer_cache == "off":
            return Lookup(None)
        try:
            answer = self._read(organization_id, version, _field(version, question))
            if answer:
                return Lookup(CacheResult.EXACT, answer)
            if settings.answer_cache != "semantic" or not _comparable_by_meaning(question):
                return Lookup(CacheResult.MISS)
            field, similarity = self._closest(organization_id, version, question, embed())
            if field and similarity and similarity >= settings.answer_cache_min_similarity:
                answer = self._read(organization_id, version, field)
                if answer:
                    return Lookup(CacheResult.SEMANTIC, answer, similarity)
            return Lookup(CacheResult.MISS, similarity=similarity)
        except redis.RedisError as exc:
            _log_failure("read", exc)
            return Lookup(CacheResult.ERROR)

    def _read(self, organization_id: UUID, version: str, field: str) -> SavedAnswer | None:
        data = self._redis.hget(self._keys(organization_id)[1], field)
        if data is None:
            return None
        try:
            entry = json.loads(data)
            if (
                entry["organization_id"] != str(organization_id)
                or entry["version"] != version
                or _expired(entry)
            ):
                return None
            answer = SavedAnswer(entry["text"], entry["citations"])
            if not answer.text or not answer.citations:
                return None
            for citation in answer.citations:
                UUID(citation["chunk_id"])
                UUID(citation["document_id"])
                citation["number"], citation["page_number"]  # must exist
            return answer
        except _DAMAGED:
            logger.warning("damaged entry in the answer cache ignored")
            return None

    def _closest(
        self, organization_id: UUID, version: str, question: str, vector: list[float]
    ) -> tuple[str | None, float | None]:
        """The saved question with the most similar meaning, among those that may match at all."""
        mine, parts = _unit(vector), decisive_parts(question)
        best: tuple[str | None, float | None] = (None, None)
        for field, data in self._redis.hgetall(self._keys(organization_id)[0]).items():
            try:
                entry = json.loads(data)
                if entry["version"] != version or _expired(entry):
                    continue
                if not compatible(entry["parts"], parts):
                    continue
                theirs = _unpack(entry["vector"])
                similarity = sum(a * b for a, b in zip(mine, theirs, strict=True))
            except _DAMAGED:
                continue
            if best[1] is None or similarity > best[1]:
                best = (field, similarity)
        return best

    def save(
        self,
        organization_id: UUID,
        version: str,
        question: str,
        vector: list[float],
        answer: SavedAnswer,
    ) -> None:
        """Remember a verified answer. The caller must have checked that `version` still holds."""
        settings = get_settings()
        if settings.answer_cache == "off":
            return
        questions, texts = self._keys(organization_id)
        field = _field(version, question)
        common = {"version": version, "saved_at": time.time()}
        text = {
            **common,
            "organization_id": str(organization_id),
            "text": answer.text,
            "citations": answer.citations,
        }
        try:
            entry = {**common, "parts": decisive_parts(question), "vector": _pack(_unit(vector))}
            comparable = _comparable_by_meaning(question)
        except _DAMAGED:
            return
        seconds = settings.answer_cache_hours * 3600
        try:
            with self._redis.pipeline(transaction=True) as pipe:
                if comparable:
                    pipe.hset(questions, field, json.dumps(entry))
                pipe.hset(texts, field, json.dumps(text))
                pipe.expire(questions, seconds)
                pipe.expire(texts, seconds)
                pipe.hlen(texts)
                count = pipe.execute()[-1]
            if count > settings.answer_cache_max_entries:
                self._shrink(questions, texts, settings.answer_cache_max_entries)
        except redis.RedisError as exc:
            _log_failure("write", exc)

    def _shrink(self, questions: str, texts: str, limit: int) -> None:
        """Remove the oldest entries, so that one organization cannot fill up Redis."""
        ages = []
        for field, data in self._redis.hgetall(texts).items():
            try:
                ages.append((float(json.loads(data)["saved_at"]), field))
            except _DAMAGED:
                ages.append((0.0, field))
        surplus = [field for _, field in sorted(ages)[: max(0, len(ages) - limit)]]
        if surplus:
            with self._redis.pipeline(transaction=True) as pipe:
                pipe.hdel(questions, *surplus)
                pipe.hdel(texts, *surplus)
                pipe.execute()

    def clear(self, organization_id: UUID) -> None:
        """Remove an organization's answers now, because they may quote a removed document.

        They could not be found any more anyway. If this fails, they are gone after some hours.
        """
        try:
            self._redis.delete(*self._keys(organization_id))
        except redis.RedisError as exc:
            _log_failure("clear", exc)


def _field(version: str, question: str) -> str:
    return hashlib.sha256(f"{version}\n{normalize(question)}".encode()).hexdigest()


def _expired(entry: dict[str, Any]) -> bool:
    # Redis removes the whole key only some time after the LAST answer was saved.
    age = time.time() - entry["saved_at"]
    return not -60 <= age <= get_settings().answer_cache_hours * 3600


def _log_failure(action: str, exc: redis.RedisError) -> None:
    # Only the type: the message of a Redis error could contain part of an answer.
    logger.warning(
        "answer cache not available", extra={"action": action, "error": type(exc).__name__}
    )


@lru_cache
def get_answer_cache() -> AnswerCache:
    """FastAPI dependency. Connects on first use, and gives up quickly without trying again."""
    settings = get_settings()
    client = redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=settings.answer_cache_timeout_seconds,
        socket_timeout=settings.answer_cache_timeout_seconds,
        retry=Retry(NoBackoff(), 0),
    )
    return AnswerCache(client)
