from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]


class DependencyStatus(BaseModel):
    name: str
    ok: bool
    latency_ms: float
    # Only the exception type (e.g. "OperationalError"), never its message: messages can
    # contain hostnames, usernames or other details an outsider should not see.
    error: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: list[DependencyStatus]
