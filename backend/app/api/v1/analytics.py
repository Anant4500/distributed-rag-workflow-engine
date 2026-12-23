"""The numbers of the dashboard, for admins and owners.

They show how much an organization uses the app and what that costs, but no question, answer or
name.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.schemas.analytics import AnalyticsResponse
from app.security.dependencies import AdminContext, DbSession
from app.services import analytics as service

router = APIRouter(prefix="/organizations/{organization_id}/analytics", tags=["analytics"])


@router.get("")
def read_analytics(
    context: AdminContext,
    db: DbSession,
    days: Literal["7", "30", "90"] = "30",
    utc_offset_minutes: Annotated[
        int,
        Query(
            ge=-14 * 60,
            le=14 * 60,
            description="The reader's clock minus UTC, such as 330 for India. Decides where a day "
            "begins. One value is used for the whole period, so days before a change to or from "
            "summer time are one hour off.",
        ),
    ] = 0,
) -> AnalyticsResponse:
    """Questions, speed, reused answers, models and processed documents of the last days."""
    return service.read_analytics(
        db, context, days=int(days), utc_offset_minutes=utc_offset_minutes
    )
