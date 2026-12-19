"""Structured (JSON) logging shared by the API and the worker.

Each log line is one JSON object, for example:
    {"ts": "...", "level": "INFO", "logger": "app.access", "msg": "request",
     "correlation_id": "3f2a...", "method": "GET", "path": "/health", "status": 200}

JSON logs can be searched and aggregated by tools such as CloudWatch, unlike free-form text.
Extra fields are added with `logger.info("msg", extra={"key": value})`.
Never put secrets, tokens or raw document text in `extra`.
"""

import json
import logging
import sys
from datetime import UTC, datetime

from app.core.request_context import get_correlation_id

# Attributes every LogRecord has; anything else on the record came from `extra=`.
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        correlation_id = get_correlation_id()
        if correlation_id:
            payload["correlation_id"] = correlation_id
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(level: str = "INFO") -> None:
    """Send all logs (ours, uvicorn's, celery's) to stdout as JSON."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())

    # Let uvicorn's loggers flow through our root handler instead of their own formatters.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
    # Our middleware writes a richer access log line (with duration and correlation ID).
    logging.getLogger("uvicorn.access").disabled = True
