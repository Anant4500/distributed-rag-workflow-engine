import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import Settings


def create_redis_client(settings: Settings) -> redis.Redis:
    """Connects on first use, and gives up quickly without trying again.

    For things that the app can do without for a while, such as reused answers and request limits.
    """
    return redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=settings.answer_cache_timeout_seconds,
        socket_timeout=settings.answer_cache_timeout_seconds,
        retry=Retry(NoBackoff(), 0),
    )
