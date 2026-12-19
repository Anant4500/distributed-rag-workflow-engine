"""Per-request / per-job correlation ID.

A `ContextVar` is like a global variable that has a separate value for every request (or Celery
task). The middleware sets it when a request starts; the JSON log formatter reads it, so every
log line can be traced back to the request or job that produced it.
"""

from contextvars import ContextVar, Token

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def get_correlation_id() -> str | None:
    return _correlation_id.get()


def set_correlation_id(value: str | None) -> Token[str | None]:
    return _correlation_id.set(value)


def reset_correlation_id(token: Token[str | None]) -> None:
    _correlation_id.reset(token)
