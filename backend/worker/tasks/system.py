"""Infrastructure tasks."""

import logging

from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="system.ping")
def ping() -> str:
    """Round-trip check: API/CLI -> Redis broker -> worker -> Redis result backend."""
    logger.info("ping received")
    return "pong"
