"""Celery application (background worker).

Start it with:  celery -A worker.celery_app:celery_app worker --loglevel=INFO
(On a Windows host add `--pool=solo`; inside Docker the default pool is fine.)

That worker processes documents and starts the sweeps. Workflows have their own queue: a second
worker with `--queues=workflows` runs them, and only that one is given the AI provider's key.
A third one with `--queues=emails` sends emails, and only that one has the password of the mail
server.

The worker imports the same `app.core.config` settings and, the same models and
services as the API (see ADR 0001).
"""

from typing import Any

from celery import Celery
from celery.signals import setup_logging as celery_setup_logging
from celery.signals import task_postrun, task_prerun

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.request_context import set_correlation_id

settings = get_settings()

celery_app = Celery(
    "rag_engine",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "worker.tasks.system",
        "worker.tasks.ingestion",
        "worker.tasks.workflows",
        "worker.tasks.emails",
    ],
)

celery_app.conf.update(
    # JSON only: never unpickle data from the broker (pickle can execute arbitrary code).
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Acknowledge a task only AFTER it finishes. If a worker crashes mid-task, the broker
    # re-delivers it. This means a task can run more than once, which is why
    # tasks must be idempotent (safe to repeat); see app/services/ingestion.py.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Take one task at a time, so long ingestion jobs aren't hoarded by one busy worker.
    worker_prefetch_multiplier=1,
    task_track_started=True,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    # Don't let an API request hang while Redis is unreachable.
    broker_transport_options={"socket_connect_timeout": 2},
    # Stop a task that never ends: first with an exception it can handle, then by force.
    task_soft_time_limit=15 * 60,
    task_time_limit=16 * 60,
    # Runs in every worker started with `--beat`. Several sweeps at once are harmless.
    beat_schedule={
        "sweep-ingestion-jobs": {
            "task": "ingestion.sweep",
            "schedule": 30.0,
            "options": {"expires": 25},  # don't pile up while no worker is running
        },
        "sweep-workflow-runs": {
            "task": "workflows.sweep",
            "schedule": 30.0,
            "options": {"expires": 25},
        },
        "sweep-emails": {
            "task": "emails.sweep",
            "schedule": 30.0,
            "options": {"expires": 25},
        },
    },
)


@celery_setup_logging.connect
def _configure_logging(**_: Any) -> None:
    # Connecting to this signal stops Celery from installing its own log format.
    setup_logging(settings.log_level)


@task_prerun.connect
def _bind_task_id(task_id: str | None = None, **_: Any) -> None:
    # Every log line written while a task runs carries its task ID as the correlation ID.
    set_correlation_id(task_id)


@task_postrun.connect
def _unbind_task_id(**_: Any) -> None:
    set_correlation_id(None)
