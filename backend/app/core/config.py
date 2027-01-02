"""Application settings.

All configuration comes from environment variables (or a local `.env` file during development),
is validated once at startup by Pydantic, and is then read through `get_settings()`.
A missing required value (for example a database password) stops the process immediately with
a clear error instead of failing later in the middle of a request.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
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
    # The storage address as seen by BROWSERS, used in signed download links. Needed when it
    # differs from s3_endpoint_url: inside Docker the API uses http://minio:9000, which a
    # browser cannot reach.
    s3_public_endpoint_url: str | None = None
    download_url_seconds: int = 60
    max_upload_bytes: int = 20 * 1024 * 1024

    # --- Ingestion ------------------------------------------------------------
    # Supported models and their vector dimensions: app/services/embeddings.py.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # Where the embedding model is stored. The Docker image contains it; elsewhere it is
    # downloaded on first use (about 70 MB).
    embedding_cache_dir: str | None = None
    max_chunks_per_document: int = 5000  # roughly 1,500 full pages

    # --- Questions and answers ------------------------------------------------
    # "fake" needs no key and sends nothing anywhere. Any other value contacts a real provider.
    llm_provider: Literal["fake", "gemini", "groq"] = "fake"
    llm_model: str = "gemini-3.5-flash-lite"  # why: docs/benchmarks/gemini-first-use.md
    llm_api_key: SecretStr | None = Field(default=None, min_length=1)
    # For the whole call, from finding the server to the last byte of the answer.
    llm_timeout_seconds: float = Field(default=45, gt=0, le=120)
    # How long the model thinks before it answers. More can help with hard questions, but takes
    # longer and uses up the tokens of the answer. Only "low" was tried so far.
    llm_thinking_level: Literal["low", "medium", "high"] = "low"
    # Groq has its own key and model, so that both providers can be set up at the same time.
    groq_api_key: SecretStr | None = Field(default=None, min_length=1)
    groq_model: str = "openai/gpt-oss-120b"
    # As above, for Groq. "medium" is Groq's own default; not compared with real calls yet.
    groq_reasoning_effort: Literal["low", "medium", "high"] = "medium"
    # The backup if the main provider is busy, too slow or down. Then two companies can receive
    # questions. Ignored with "fake".
    llm_second_provider: Literal["none", "gemini", "groq"] = "none"
    # "off": the main provider answers everything. "rules": the second one gets commands such as
    # /compare and harder questions. That did not help in our test: docs/benchmarks/two-models.md.
    llm_routing: Literal["off", "rules"] = "off"
    # "on": the model that answered reads its answer again, and statements without support in the
    # sources are left out. One more request per new answer. Not in test mode.
    # It missed real mistakes in our tests: docs/benchmarks/second-check.md.
    answer_check: Literal["off", "on"] = "off"
    # Only controls the warning shown to users. Consent is needed for paid providers as well.
    llm_free_tier: bool = True
    # US dollars per million tokens, for cost ESTIMATES. Leave empty if unknown.
    llm_input_price_per_million: Decimal | None = None
    llm_output_price_per_million: Decimal | None = None
    groq_input_price_per_million: Decimal | None = None
    groq_output_price_per_million: Decimal | None = None
    # "vector" finds similar meaning, "keyword" finds the same words, "hybrid" merges both lists.
    # All three are supported; "vector" is the default. See ADR 0009.
    retrieval_mode: Literal["vector", "keyword", "hybrid"] = "vector"
    retrieval_top_k: int = Field(default=6, ge=1, le=20)
    # For "keyword" and "hybrid": how many chunks each search finds at most. Only for "hybrid": the
    # constant k of the merge formula 1 / (k + rank). A larger k makes the exact position in a list
    # matter less.
    retrieval_candidates: int = Field(default=20, ge=20, le=100)  # never below top_k
    retrieval_rrf_k: int = Field(default=60, ge=1)
    # Cosine similarity below which a chunk is considered unrelated. Depends on the embedding
    # model; measured for the default one in ADR 0008.
    retrieval_min_similarity: float = 0.5

    # --- Reusing answers (ADR 0010) -------------------------------------------
    # "exact": only for the same question. "semantic": also for one with the same meaning.
    answer_cache: Literal["off", "exact", "semantic"] = "semantic"
    # Only for "semantic". Measured for the default embedding model; others need another limit.
    # See docs/benchmarks/question-matching.md.
    answer_cache_min_similarity: float = Field(default=0.94, ge=0, le=1)
    answer_cache_hours: int = Field(default=24, ge=1, le=168)
    answer_cache_max_entries: int = Field(default=200, ge=1, le=1000)  # per organization
    answer_cache_timeout_seconds: float = Field(default=0.25, gt=0, le=2)

    @field_validator("llm_thinking_level", "groq_reasoning_effort", mode="before")
    @classmethod
    def _ignore_case(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value

    @field_validator(
        "llm_api_key",
        "groq_api_key",
        "llm_input_price_per_million",
        "llm_output_price_per_million",
        "groq_input_price_per_million",
        "groq_output_price_per_million",
        "smtp_username",
        "smtp_password",
        mode="before",
    )
    @classmethod
    def _empty_means_unset(cls, value: object) -> object:
        return None if value == "" else value

    # --- Authentication -------------------------------------------------------
    # Signs access tokens. Optional here because only the API needs it: the worker is not given it.
    # At least 32 characters, so the placeholder in .env.example is rejected at startup.
    jwt_secret: SecretStr | None = Field(default=None, min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # --- Emails (ADR 0017) ----------------------------------------------------
    # "off": the app sends none, owners copy invitation links, and there is no "forgot password".
    email_delivery: Literal["off", "smtp"] = "off"
    # Links in emails lead here. Never taken from a request: whoever sends one could name their own
    # website, and would then receive the links of other people.
    website_url: str = "http://localhost:5173"
    # By default, the test mailbox of docker-compose.yml, which passes nothing on.
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_security: Literal["none", "starttls", "tls"] = "none"
    # Only the worker that sends emails is given these two.
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    email_from: str = "Evidoc <no-reply@evidoc.test>"
    # For the whole app, in any 24 hours. Choose a little less than the mail service allows.
    emails_per_day: int = Field(default=90, ge=1)
    emails_kept_for_accounts: int = Field(default=20, ge=0)  # of these, not for invitations
    emails_per_organization_per_day: int = Field(default=50, ge=0)

    # --- Request limits (ADR 0015) --------------------------------------------
    # Small on purpose: this is a portfolio project on free plans. "off" is for automated tests.
    rate_limits: Literal["on", "off"] = "on"
    limit_failed_sign_ins: int = Field(default=5, ge=1)  # per account and address, 15 minutes
    limit_failed_sign_ins_per_address: int = Field(default=30, ge=1)  # 15 minutes
    limit_new_accounts_per_hour: int = Field(default=5, ge=1)  # per address
    # Per address. Higher, because all employees of a new office may join on the same day.
    limit_invitation_links_per_hour: int = Field(default=100, ge=1)
    limit_join_requests_per_address: int = Field(default=30, ge=1)  # per hour
    # "Forgot password" and the link to confirm an address: per email address, and per internet
    # address. Higher for opening the links, because a page looks up its link first.
    limit_password_emails_per_hour: int = Field(default=3, ge=1)
    limit_password_emails_per_address: int = Field(default=10, ge=1)  # per hour, 2 times per day
    limit_account_links_per_hour: int = Field(default=30, ge=1)
    # All others are per person.
    limit_new_organizations_per_day: int = Field(default=5, ge=1)
    limit_join_requests_per_hour: int = Field(default=10, ge=1)  # wrong IDs count as well
    limit_invites_per_hour: int = Field(default=30, ge=1)  # each for up to 500 people
    limit_questions_per_minute: int = Field(default=10, ge=1)
    limit_questions_per_day: int = Field(default=100, ge=1)
    limit_uploads_per_hour: int = Field(default=30, ge=1)
    limit_workflows_per_hour: int = Field(default=10, ge=1)

    # --- Budgets (ADR 0015) ---------------------------------------------------
    # Requests to real AI models per organization, from midnight to midnight UTC.
    ai_requests_per_day: int = Field(default=300, ge=0)
    # The same for the whole app, in any 24 hours, because all organizations share one key. Choose a
    # little less than the provider allows. LLM_... is for Gemini.
    llm_requests_per_day: int = Field(default=400, ge=1)
    groq_requests_per_day: int = Field(default=90, ge=1)  # Groq's free plan has 100
    max_documents_per_organization: int = Field(default=500, ge=1)
    max_storage_mb_per_organization: int = Field(default=1024, ge=1)
    # All organizations together. For a disk of 100 GB: with the passages in the database and seven
    # backups, 1 GB of text files needs up to 31 GB. See ADR 0015.
    max_storage_mb_total: int = Field(default=3072, ge=1)

    # --- HTTP -----------------------------------------------------------------
    # Browser origins allowed to call the API (the Vite dev server by default).
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    readiness_timeout_seconds: float = 2.0

    @property
    def jwt_signing_key(self) -> str:
        if self.jwt_secret is None:
            raise RuntimeError("JWT_SECRET is required to run the API")
        return self.jwt_secret.get_secret_value()

    @property
    def secure_cookies(self) -> bool:
        """Send auth cookies over HTTPS only (local development uses plain HTTP)."""
        return self.environment == "production"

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
