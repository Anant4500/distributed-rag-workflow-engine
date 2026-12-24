"""Celery entry points for emails. The logic is in `app.services.emails`."""

from uuid import UUID

from app.services.emails import TASK_NAME, send_email, sweep_emails
from app.services.mailer import get_mailer
from app.services.rate_limits import get_rate_limiter
from worker.celery_app import celery_app


# Shorter than the lease of an email, so that a slow worker cannot meet its successor.
@celery_app.task(name=TASK_NAME, ignore_result=True, soft_time_limit=60, time_limit=90)
def send(email_id: str, user_id: str | None, organization_id: str | None) -> None:
    ids = [UUID(value) if value else None for value in (user_id, organization_id)]
    send_email(UUID(email_id), *ids, mailer=get_mailer(), limits=get_rate_limiter())


@celery_app.task(name="emails.sweep", ignore_result=True)
def sweep() -> None:
    sweep_emails()
