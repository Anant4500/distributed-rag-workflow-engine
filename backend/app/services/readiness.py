"""Dependency checks behind `GET /ready`.

Each check gets a short timeout and all of them run in parallel, so a dead dependency makes
`/ready` answer "not ready" within ~2 seconds instead of hanging.

Anybody may ask, without signing in, and each check opens new connections. So the result is used for
all who ask within two seconds.
"""

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import copy_context
from threading import Lock

import redis
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.schemas.health import DependencyStatus, ReadinessResponse
from app.services.storage import create_s3_client

logger = logging.getLogger(__name__)

Check = Callable[[Settings], None]
REUSED_SECONDS = 2


def check_database(settings: Settings) -> None:
    # A throwaway connection (NullPool) so the check measures a real connect, not a pooled one.
    engine = create_engine(
        settings.database_url,
        poolclass=NullPool,
        connect_args={"connect_timeout": max(1, int(settings.readiness_timeout_seconds))},
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    finally:
        engine.dispose()


def check_redis(settings: Settings) -> None:
    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.readiness_timeout_seconds,
        socket_timeout=settings.readiness_timeout_seconds,
    )
    try:
        client.ping()
    finally:
        client.close()


def check_storage(settings: Settings) -> None:
    client = create_s3_client(settings, timeout_seconds=settings.readiness_timeout_seconds)
    client.head_bucket(Bucket=settings.s3_bucket)  # also proves the bucket exists


# Name -> check. Tests replace entries here to simulate an outage.
CHECKS: dict[str, Check] = {
    "postgres": check_database,
    "redis": check_redis,
    "storage": check_storage,
}


def _run_check(name: str, check: Check, settings: Settings) -> DependencyStatus:
    started = time.perf_counter()
    try:
        check(settings)
        error = None
    except Exception as exc:  # any failure simply means "not ready"
        error = type(exc).__name__
        logger.warning("readiness check failed", extra={"dependency": name, "error": error})
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return DependencyStatus(name=name, ok=error is None, latency_ms=latency_ms, error=error)


def check_readiness(settings: Settings) -> ReadinessResponse:
    # Per-library timeouts don't cover everything (e.g. a slow DNS lookup), so the whole check
    # also has a hard deadline. A check still running at the deadline is reported as failed.
    deadline_seconds = settings.readiness_timeout_seconds + 0.5
    pool = ThreadPoolExecutor(max_workers=len(CHECKS))
    try:
        # copy_context() keeps the request's correlation ID in log lines written by the threads.
        futures = {
            name: pool.submit(copy_context().run, _run_check, name, check, settings)
            for name, check in CHECKS.items()
        }
        wait(futures.values(), timeout=deadline_seconds)
        results = []
        for name, future in futures.items():
            if future.done():
                results.append(future.result())
            else:
                logger.warning("readiness check timed out", extra={"dependency": name})
                results.append(
                    DependencyStatus(
                        name=name,
                        ok=False,
                        latency_ms=deadline_seconds * 1000,
                        error="DeadlineExceeded",
                    )
                )
    finally:
        # Don't block the response waiting for a stuck check; its thread finishes on its own.
        pool.shutdown(wait=False, cancel_futures=True)
    status = "ready" if all(result.ok for result in results) else "not_ready"
    return ReadinessResponse(status=status, checks=results)


class Readiness:
    """Remembers the last result for a moment. One for each app."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._last: ReadinessResponse | None = None
        self._until = 0.0

    def report(self, settings: Settings) -> ReadinessResponse:
        with self._lock:  # the others wait for the same result, instead of checking as well
            if self._last is None or time.monotonic() >= self._until:
                self._last = check_readiness(settings)
                self._until = time.monotonic() + REUSED_SECONDS
            return self._last
