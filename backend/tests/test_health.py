import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services import readiness


def test_health_is_ok_without_touching_dependencies(client: TestClient, monkeypatch) -> None:
    # Even if every dependency is down, liveness must still succeed.
    def boom(_settings) -> None:
        raise AssertionError("/health must not call dependency checks")

    monkeypatch.setattr(readiness, "CHECKS", {"postgres": boom})
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_request_id_is_generated_and_returned(client: TestClient) -> None:
    response = client.get("/health")
    request_id = response.headers["x-request-id"]
    assert len(request_id) == 32  # uuid4 hex


def test_safe_client_request_id_is_kept(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "trace-abc_123"})
    assert response.headers["x-request-id"] == "trace-abc_123"


def test_unsafe_client_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "bad id\n{json-injection}"})
    assert response.headers["x-request-id"] != "bad id\n{json-injection}"
    assert len(response.headers["x-request-id"]) == 32


def test_ready_returns_503_and_hides_error_details_when_a_dependency_fails(
    client: TestClient, monkeypatch
) -> None:
    def healthy(_settings) -> None:
        return None

    def broken(_settings) -> None:
        raise ConnectionError("password=hunter2 host=db.internal")

    monkeypatch.setattr(readiness, "CHECKS", {"postgres": broken, "redis": healthy})
    response = client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    checks = {check["name"]: check for check in body["checks"]}
    assert checks["postgres"] == {**checks["postgres"], "ok": False, "error": "ConnectionError"}
    assert checks["redis"]["ok"] is True
    assert "hunter2" not in response.text  # exception message must never leak


def test_ready_answers_within_deadline_when_a_dependency_hangs(
    client: TestClient, monkeypatch
) -> None:
    release = threading.Event()

    def hangs(_settings) -> None:
        release.wait(timeout=10)  # simulates e.g. a DNS lookup that never returns

    monkeypatch.setattr(readiness, "CHECKS", {"storage": hangs})
    client.app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"readiness_timeout_seconds": 0.2}
    )
    started = time.perf_counter()
    try:
        response = client.get("/ready")
    finally:
        release.set()
        client.app.dependency_overrides.clear()

    assert time.perf_counter() - started < 2
    assert response.status_code == 503
    assert response.json()["checks"][0]["error"] == "DeadlineExceeded"


@pytest.mark.integration
def test_ready_with_real_dependencies(client: TestClient, migrated_db: None, bucket) -> None:
    response = client.get("/ready")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert {check["name"] for check in body["checks"]} == {"postgres", "redis", "storage"}
