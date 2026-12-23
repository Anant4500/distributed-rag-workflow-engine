"""Celery entry points for workflows. The logic is in `app.workflows`."""

from uuid import UUID

from app.core.config import get_settings
from app.llm import get_llm
from app.services.embeddings import get_embedder
from app.workflows.runs import TASK_NAME, execute_run, sweep_runs
from worker.celery_app import celery_app


# Shorter than for documents, and a little longer than the limit that the run watches itself.
@celery_app.task(name=TASK_NAME, ignore_result=True, soft_time_limit=11 * 60, time_limit=12 * 60)
def run_workflow(organization_id: str, user_id: str, run_id: str) -> None:
    execute_run(
        UUID(organization_id),
        UUID(user_id),
        UUID(run_id),
        llm=get_llm(),
        settings=get_settings(),
        load_embedder=get_embedder,
    )


@celery_app.task(name="workflows.sweep", ignore_result=True)
def sweep() -> None:
    sweep_runs()
