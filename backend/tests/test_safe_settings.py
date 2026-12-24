"""The app in production: which settings it refuses, and what it tells browsers."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import get_settings
from app.main import create_app

SAFE = {
    "environment": "production",
    "rate_limits": "on",
    "cors_origins": ["https://app.example.com"],
    "s3_endpoint_url": "http://minio:9000",  # only inside our own network
    "s3_public_endpoint_url": "https://files.example.com",
    "db_app_password": SecretStr("a-long-password-of-the-database"),
    "s3_secret_key": SecretStr("a-long-password-of-the-storage"),
}


@pytest.fixture
def production(monkeypatch):
    def change(**values):
        for name, value in (SAFE | values).items():
            monkeypatch.setattr(get_settings(), name, value)

    return change


EMAILS = {
    "email_delivery": "smtp",
    "website_url": "https://app.example.com",
    "smtp_security": "starttls",
    "email_from": "Evidoc <no-reply@example.com>",
}


def test_safe_settings_are_accepted(production) -> None:
    production()
    create_app()
    production(**EMAILS)
    create_app()
    production(cors_origins=[])  # the website and the API have the same address
    create_app()
    production(s3_endpoint_url=None, s3_public_endpoint_url=None)  # AWS
    create_app()


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("rate_limits", "off", "RATE_LIMITS"),
        ("cors_origins", ["*"], "CORS_ORIGINS"),
        ("cors_origins", ["https://*.example.com"], "CORS_ORIGINS"),
        ("cors_origins", ["http://app.example.com"], "CORS_ORIGINS"),
        ("cors_origins", ["https://app.example.com", "http://localhost:5173"], "CORS_ORIGINS"),
        ("cors_origins", ["https://localhost"], "CORS_ORIGINS"),
        ("s3_public_endpoint_url", "http://files.example.com", "S3_PUBLIC_ENDPOINT_URL"),
        ("s3_public_endpoint_url", None, "S3_PUBLIC_ENDPOINT_URL"),
        ("db_app_password", SecretStr("change-me-app"), "DB_APP_PASSWORD"),
        ("s3_secret_key", SecretStr("change-me-minio-secret"), "S3_SECRET_KEY"),
        ("jwt_secret", SecretStr("change-me-jwt-secret" * 2), "JWT_SECRET"),
        ("website_url", "http://localhost:5173", "WEBSITE_URL"),
        ("website_url", "http://app.example.com", "WEBSITE_URL"),
        ("smtp_security", "none", "SMTP_SECURITY"),
        ("email_from", "Evidoc <no-reply@evidoc.test>", "EMAIL_FROM"),
    ],
)
def test_dangerous_settings_are_refused(production, name, value, problem) -> None:
    production(**EMAILS | {name: value})
    with pytest.raises(RuntimeError, match="Not safe for production") as refused:
        create_app()
    assert problem in str(refused.value)
    assert "change-me" not in str(refused.value)  # never a value, only the name


def test_all_problems_are_named_at_once(production) -> None:
    production(rate_limits="off", cors_origins=["*"])
    with pytest.raises(RuntimeError, match="(?s)RATE_LIMITS.*CORS_ORIGINS"):
        create_app()


def test_the_defaults_are_only_for_development(monkeypatch) -> None:
    """Somebody who sets nothing but ENVIRONMENT must not end up online by accident."""
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        create_app()


@pytest.mark.parametrize("path", ["/health", "/does-not-exist", "/api/v1/users/me"])
def test_every_answer_has_the_headers(path) -> None:
    """Also errors, which are made in several places."""
    headers = TestClient(create_app()).get(path).headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in headers  # this computer has no HTTPS


def test_too_large_and_foreign_requests_have_them_as_well() -> None:
    http = TestClient(create_app())
    too_large = http.post("/api/v1/auth/login", headers={"Content-Length": "99999999"})
    assert (too_large.status_code, too_large.headers["X-Frame-Options"]) == (413, "DENY")
    preflight = {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    foreign = http.options("/api/v1/auth/login", headers=preflight)
    assert (foreign.status_code, foreign.headers["X-Frame-Options"]) == (400, "DENY")
    assert "Access-Control-Allow-Origin" not in foreign.headers


def test_production_uses_https_and_has_no_interactive_documentation(production) -> None:
    production()
    http = TestClient(create_app(), base_url="https://api.example.com")
    assert http.get("/health").headers["Strict-Transport-Security"] == "max-age=31536000"
    assert [http.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    own = http.get("/health", headers={"Origin": "https://app.example.com"})
    assert own.headers["Access-Control-Allow-Origin"] == "https://app.example.com"
    foreign = http.get("/health", headers={"Origin": "http://localhost:5173"})
    assert "Access-Control-Allow-Origin" not in foreign.headers


@pytest.mark.integration
def test_the_cookie_is_sent_only_over_https_in_production(production, new_user) -> None:
    alice = new_user("alice")
    production()
    response = alice.http.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    cookie = response.headers["Set-Cookie"].lower()
    assert all(word in cookie for word in ("; secure", "httponly", "samesite=strict"))
