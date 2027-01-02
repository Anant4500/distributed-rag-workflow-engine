"""FastAPI application entry point: `uvicorn app.main:app`."""

from functools import partial

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging
from app.core.middleware import RequestContextMiddleware
from app.core.production import check_production
from app.core.security_headers import SecurityHeadersMiddleware
from app.llm import create_provider, create_second_provider
from app.security.dependencies import check_access_token
from app.services.embeddings import check_embedding_model
from app.services.readiness import Readiness


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    # Fail now, with a clear message, rather than on the first login or question.
    _ = settings.jwt_signing_key
    check_production(settings)
    check_embedding_model(settings.embedding_model)
    create_provider(settings)
    create_second_provider(settings)

    is_production = settings.environment == "production"
    app = FastAPI(
        title="Multi-Tenant RAG & Agentic Workflow Engine",
        version="0.5.0",
        # Nobody needs the interactive documentation online, so there is one thing less to protect.
        openapi_url=None if is_production else "/openapi.json",
    )

    app.add_middleware(
        BodyLimitMiddleware,
        max_upload_bytes=settings.max_upload_bytes,
        check_sign_in=partial(check_access_token, settings),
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
    app.add_middleware(SecurityHeadersMiddleware, https_only=is_production)
    app.add_middleware(RequestContextMiddleware)

    app.state.readiness = Readiness()
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
