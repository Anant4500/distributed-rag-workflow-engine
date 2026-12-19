from worker.celery_app import celery_app
from worker.tasks.system import ping


def test_ping_task_is_registered() -> None:
    assert "system.ping" in celery_app.tasks


def test_ping_task_returns_pong() -> None:
    # .apply() runs the task in this process (no broker needed): this tests the task's logic.
    # The real broker round-trip is checked manually with the command in the README.
    assert ping.apply().get() == "pong"


def test_worker_uses_safe_serialisation_and_late_acks() -> None:
    conf = celery_app.conf
    assert conf.accept_content == ["json"]
    assert conf.task_acks_late is True
    assert conf.worker_prefetch_multiplier == 1
