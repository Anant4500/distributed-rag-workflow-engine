"""FastAPI application entry point: `uvicorn app.main:app`."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.middleware import RequestContextMiddleware


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(
        title="Multi-Tenant RAG & Agentic Workflow Engine",
        version="0.1.0",
    )

    # Middleware added last runs first, so the request ID wraps everything (including CORS).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # explicit list; never "*" with credentials
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
