"""Liveness and readiness endpoints (served at the root, outside /api/v1).

They live at the root because load balancers and container orchestrators probe fixed paths that
should not change when the API version changes.
"""

from fastapi import APIRouter, Depends, Response, status

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.readiness import check_readiness

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness: the process is running. Deliberately touches no dependencies."""
    return HealthResponse(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def ready(response: Response, settings: Settings = Depends(get_settings)) -> ReadinessResponse:
    """Readiness: Postgres, Redis and the storage bucket are all reachable."""
    report = check_readiness(settings)
    if report.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report
