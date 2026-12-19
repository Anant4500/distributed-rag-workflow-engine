"""Versioned API router, mounted at /api/v1.

Feature routers (auth, organizations, documents, ...) are included here as they are built,
starting in Week 2.
"""

from fastapi import APIRouter

api_router = APIRouter()
