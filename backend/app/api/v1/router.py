"""Versioned API router, mounted at /api/v1. Feature routers are included here as they are built."""

from fastapi import APIRouter

from app.api.v1 import analytics, auth, chat, documents, joining, organizations, users, workflows
from app.schemas.errors import ErrorResponse

api_router = APIRouter(
    responses={"4XX": {"model": ErrorResponse, "description": "Error with a stable `code`"}}
)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(organizations.router)
api_router.include_router(joining.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(workflows.router)
api_router.include_router(analytics.router)
