"""How often one person, or one internet address, may do something. See ADR 0015.

A limit such as "10 questions per minute" is a sliding window: Redis keeps the time of each counted
request, and forgets it after a minute. So at any moment, the last 60 seconds contain at most 10.
(Counting per calendar minute would be simpler, but allows 10 at 11:59:59 and 10 more at 12:00:00.)

If Redis is down, nothing is limited, and the log says so. The other choice would be that nobody
can sign in.
"""

import hashlib
import logging
import math
import uuid
from dataclasses import dataclass
from functools import lru_cache

import redis

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError
from app.core.redis_client import create_redis_client

logger = logging.getLogger(__name__)

MINUTE = 60
QUARTER = 15 * MINUTE
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# Redis runs a script without anything in between. So two requests at the same moment cannot both
# get the last free place. A refused request is not counted, whichever limit refused it.
#   KEYS: one sorted set per limit, with the time of each request in milliseconds
#   ARGV: an ID for this request, then the count and the seconds of each limit
# Returns the milliseconds to wait, or 0 if the request may go on.
_SCRIPT = """
local clock = redis.call('TIME')
local now = clock[1] * 1000 + math.floor(clock[2] / 1000)
local wait = 0
for i, key in ipairs(KEYS) do
  local count, window = tonumber(ARGV[2 * i]), ARGV[2 * i + 1] * 1000
  redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
  local used = redis.call('ZCARD', key)
  if used >= count then
    -- There is a free place again when this one is forgotten.
    local next_free = redis.call('ZRANGE', key, used - count, used - count, 'WITHSCORES')
    wait = math.max(wait, next_free[2] + window - now)
  end
end
if wait > 0 then
  return wait
end
for i, key in ipairs(KEYS) do
  redis.call('ZADD', key, now, ARGV[1])
  redis.call('PEXPIRE', key, ARGV[2 * i + 1] * 1000)
end
return 0
"""


@dataclass(frozen=True)
class Limit:
    name: str
    who: str
    count: int
    seconds: int

    @property
    def key(self) -> str:
        # Hashed, so that nobody can read emails and internet addresses in Redis.
        who = hashlib.sha256(self.who.encode()).hexdigest()[:32]
        return f"limits:{self.name}:{self.seconds}:{who}"


@dataclass(frozen=True)
class Attempt:
    """A counted request. `RateLimiter.forget` takes it back."""

    id: str
    keys: tuple[str, ...]


class RateLimiter:
    def __init__(self, client: redis.Redis) -> None:
        self._redis = client
        self._script = client.register_script(_SCRIPT)

    # --- What is limited --------------------------------------------------------------------------

    def sign_in(self, email: str, address: str) -> Attempt:
        """Call before the password is checked, and `forget` the attempt if it was right.

        Counting first is what stops many guesses at the same moment. The limit is for an account
        AND an address together: with one for the account alone, anybody could lock out its owner.
        """
        settings = get_settings()
        return self.count(
            "Too many wrong sign-in attempts.",
            _wrong_passwords(email, address),
            Limit("sign-in-address", address, settings.limit_failed_sign_ins_per_address, QUARTER),
        )

    def allow_sign_in_again(self, email: str, address: str) -> None:
        """After somebody has chosen a new password with a link from their mailbox. Whoever forgot
        the old one has often tried it five times, and the new one must work at once."""
        if get_settings().rate_limits == "off":
            return
        try:
            self._redis.delete(_wrong_passwords(email, address).key)
        except redis.RedisError as exc:
            _log_failure("allow", exc)

    def account_email(self, kind: str, email: str, address: str) -> None:
        """Asking for a link by email. Counted for every address that is typed, also for one without
        an account, so that a refusal does not tell which ones exist."""
        settings = get_settings()
        per_address = settings.limit_password_emails_per_address
        self.count(
            "Too many emails.",
            Limit(f"{kind}-email", email.lower(), settings.limit_password_emails_per_hour, HOUR),
            Limit("email-address", address, per_address, HOUR),
            Limit("email-address", address, 2 * per_address, DAY),
        )

    def account_link(self, address: str) -> None:
        """Opening or using such a link."""
        count = get_settings().limit_account_links_per_hour
        self.count("Too many tries.", Limit("account-link", address, count, HOUR))

    def new_account(self, address: str) -> None:
        # Also counts attempts with a known email, because they tell whether it has an account.
        count = get_settings().limit_new_accounts_per_hour
        self.count("Too many new accounts.", Limit("new-account", address, count, HOUR))

    def invitation_link(self, address: str) -> None:
        """Opening or using an invitation link."""
        count = get_settings().limit_invitation_links_per_hour
        self.count("Too many tries.", Limit("invitation-link", address, count, HOUR))

    def join_request(self, user_id: uuid.UUID, address: str) -> None:
        """Asking to join. Counts wrong IDs as well, so that nobody can try many of them."""
        settings = get_settings()
        self.count(
            "Too many tries.",
            Limit("join-request", str(user_id), settings.limit_join_requests_per_hour, HOUR),
            Limit("join-address", address, settings.limit_join_requests_per_address, HOUR),
        )

    def invite(self, user_id: uuid.UUID) -> None:
        count = get_settings().limit_invites_per_hour
        self.count("Too many invitations.", Limit("invite", str(user_id), count, HOUR))

    def new_organization(self, user_id: uuid.UUID) -> None:
        # Each organization has its own budgets, so nobody may simply make more of them.
        count = get_settings().limit_new_organizations_per_day
        self.count(
            "Too many new organizations.", Limit("new-organization", str(user_id), count, DAY)
        )

    def question(self, user_id: uuid.UUID) -> None:
        settings, who = get_settings(), str(user_id)
        self.count(
            "Too many questions.",
            Limit("question", who, settings.limit_questions_per_minute, MINUTE),
            Limit("question", who, settings.limit_questions_per_day, DAY),
        )

    def processing(self, user_id: uuid.UUID) -> None:
        """Uploading a document, or processing one again: a worker has the same work with both."""
        count = get_settings().limit_uploads_per_hour
        self.count("Too many uploads.", Limit("upload", str(user_id), count, HOUR))

    def workflow(self, user_id: uuid.UUID) -> None:
        count = get_settings().limit_workflows_per_hour
        self.count("Too many workflows.", Limit("workflow", str(user_id), count, HOUR))

    def ai_request(self, provider: str) -> bool:
        """Whether the whole app may send one more request to this provider. If so, count it."""
        settings = get_settings()
        count = {
            "gemini": settings.llm_requests_per_day,
            "groq": settings.groq_requests_per_day,
        }.get(provider)
        if count is None:
            return True
        try:
            self.count("Too many AI requests.", Limit("ai-request", provider, count, DAY))
        except TooManyRequestsError:
            return False
        return True

    def email(self, *, is_urgent: bool) -> Attempt:
        """One more email of the whole app, because the free plans of mail services allow only a few
        per day. The last ones are kept for people who cannot sign in: many invitations must not
        stop them."""
        settings = get_settings()
        count = settings.emails_per_day
        if not is_urgent:
            count = max(1, count - settings.emails_kept_for_accounts)
        return self.count("Too many emails.", Limit("email", "all", count, DAY))

    # --- How --------------------------------------------------------------------------------------

    def count(self, refusal: str, *limits: Limit) -> Attempt:
        """Count one request, or raise `TooManyRequestsError` if any of the limits is reached."""
        attempt = Attempt(uuid.uuid4().hex, tuple(limit.key for limit in limits))
        if get_settings().rate_limits == "off":
            return attempt
        numbers = [number for limit in limits for number in (limit.count, limit.seconds)]
        try:
            wait = self._script(keys=attempt.keys, args=[attempt.id, *numbers])
        except redis.RedisError as exc:
            _log_failure("count", exc)
            return attempt
        if wait:
            seconds = math.ceil(wait / 1000)
            logger.warning(
                "request limit reached", extra={"limit": limits[0].name, "retry_after": seconds}
            )
            raise TooManyRequestsError(
                "too_many_requests", f"{refusal} Please try again in {_words(seconds)}.", seconds
            )
        return attempt

    def forget(self, attempt: Attempt) -> None:
        if get_settings().rate_limits == "off":
            return
        try:
            with self._redis.pipeline(transaction=True) as pipe:
                for key in attempt.keys:
                    pipe.zrem(key, attempt.id)
                pipe.execute()
        except redis.RedisError as exc:
            _log_failure("forget", exc)


def _wrong_passwords(email: str, address: str) -> Limit:
    count = get_settings().limit_failed_sign_ins
    return Limit("sign-in-account", f"{email.lower()} {address}", count, QUARTER)


def _words(seconds: int) -> str:
    """Rounded up, so that nobody comes back too early."""
    if seconds <= MINUTE:
        return "1 second" if seconds == 1 else f"{seconds} seconds"
    if seconds <= HOUR:
        return f"{math.ceil(seconds / MINUTE)} minutes"
    return f"{math.ceil(seconds / HOUR)} hours"


def _log_failure(action: str, exc: redis.RedisError) -> None:
    logger.warning(
        "request limits not available", extra={"action": action, "error": type(exc).__name__}
    )


@lru_cache
def get_rate_limiter() -> RateLimiter:
    """FastAPI dependency."""
    return RateLimiter(create_redis_client(get_settings()))
