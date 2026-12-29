# syntax=docker/dockerfile:1
# One image for the API, the Celery worker, migrations and tests (see ADR 0001).
#   target "dev"  : includes test/lint tools; used by docker compose
#   target "prod" : runtime dependencies only; used by docker-compose.production.yml

FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12.6 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    EMBEDDING_CACHE_DIR=/opt/models \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app
# Run as an unprivileged user, never as root.
RUN useradd --create-home --uid 1000 appuser
# Copy only the dependency files first: this layer is cached until dependencies change,
# so editing code doesn't trigger a full reinstall.
COPY pyproject.toml uv.lock .python-version ./

FROM base AS dev
RUN uv sync --frozen
# Put the embedding model in the image, so a worker never depends on a download at runtime.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV EMBEDDING_MODEL=$EMBEDDING_MODEL
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir='/opt/models')" \
    && chmod -R a+rX /opt/models
ENV HF_HUB_OFFLINE=1
COPY . .
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM base AS prod
RUN uv sync --frozen --no-dev
# Put the embedding model in the image, so a worker never depends on a download at runtime.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV EMBEDDING_MODEL=$EMBEDDING_MODEL
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir='/opt/models')" \
    && chmod -R a+rX /opt/models
ENV HF_HUB_OFFLINE=1
# Without tests and scripts: one of them creates accounts with a known password.
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY worker ./worker
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
