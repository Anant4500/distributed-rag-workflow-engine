"""Celery entry points for document ingestion. The logic is in `app.services.ingestion`."""

from uuid import UUID

from app.services.embeddings import get_embedder
from app.services.ingestion import TASK_NAME, process_job, requeue_overdue_jobs
from app.services.storage import get_storage
from worker.celery_app import celery_app


@celery_app.task(name=TASK_NAME, ignore_result=True)
def process_document(organization_id: str, job_id: str) -> None:
    process_job(UUID(organization_id), UUID(job_id), get_storage(), get_embedder)


@celery_app.task(name="ingestion.sweep", ignore_result=True)
def sweep() -> None:
    requeue_overdue_jobs()
