"""Application settings.

All configuration comes from environment variables (or a local `.env` file during development),
is validated once at startup by Pydantic, and is then read through `get_settings()`.
A missing required value (for example a database password) stops the process immediately with
a clear error instead of failing later in the middle of a request.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # `.env` when started from the repo root, `../.env` when started from backend/.
        # Real environment variables always win over values in these files.
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # --- PostgreSQL ---------------------------------------------------------
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "ragengine"

    # Runtime role (API + worker). Required.
    db_app_user: str = "app_user"
    db_app_password: SecretStr

    # Owner role (migrations only). Optional: the API and worker are not given it.
    db_owner_user: str = "app_owner"
    db_owner_password: SecretStr | None = None

    # --- Redis / Celery -------------------------------------------------------
    redis_url: str = "redis://127.0.0.1:6379/0"
    celery_broker_url: str = "redis://127.0.0.1:6379/1"
    celery_result_backend: str = "redis://127.0.0.1:6379/2"

    # --- Object storage -------------------------------------------------------
    # None means "real AWS S3"; set it to the MinIO URL locally.
    s3_endpoint_url: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_bucket: str = "documents"
    s3_region: str = "us-east-1"

    # --- HTTP -----------------------------------------------------------------
    # Browser origins allowed to call the API (the Vite dev server by default).
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    readiness_timeout_seconds: float = 2.0

    def _postgres_url(self, user: str, password: SecretStr) -> URL:
        # URL.create escapes special characters in passwords correctly.
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def database_url(self) -> URL:
        """Connection URL for the least-privilege runtime role."""
        return self._postgres_url(self.db_app_user, self.db_app_password)

    @property
    def migrations_database_url(self) -> URL:
        """Connection URL for the owner role. Only migrations should use this."""
        if self.db_owner_password is None:
            raise RuntimeError("DB_OWNER_PASSWORD is required to run migrations")
        return self._postgres_url(self.db_owner_user, self.db_owner_password)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings object (created on first call)."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
