"""With ENVIRONMENT=production, the API refuses to start if a setting would be dangerous online."""

from urllib.parse import urlsplit

from app.core.config import Settings

_PLACEHOLDER = "change-me"  # as in .env.example


def _is_public_https(url: str) -> bool:
    parts = urlsplit(url)
    is_local = parts.hostname in (None, "localhost", "127.0.0.1", "::1") or "*" in url
    return parts.scheme == "https" and not is_local


def find_problems(settings: Settings) -> list[str]:
    """What is wrong, without any value: these texts end up in logs."""
    problems = []
    if settings.rate_limits != "on":
        problems.append("RATE_LIMITS must be on.")
    if not all(_is_public_https(origin) for origin in settings.cors_origins):
        problems.append(
            "CORS_ORIGINS may contain only https:// addresses of the website, and no '*'. "
            "Use [] if the website and the API have the same address."
        )
    # Where browsers download documents from. None means AWS, which always uses HTTPS.
    storage = settings.s3_public_endpoint_url or settings.s3_endpoint_url
    if storage and not _is_public_https(storage):
        problems.append(
            "S3_PUBLIC_ENDPOINT_URL must be an https:// address that browsers can reach."
        )
    if settings.email_delivery == "smtp":
        if not _is_public_https(settings.website_url):
            problems.append("WEBSITE_URL must be the https:// address of the website.")
        if settings.smtp_security == "none":
            problems.append("SMTP_SECURITY must be starttls or tls: emails contain secret links.")
        if settings.email_from.rstrip("> ").endswith(".test"):
            problems.append("EMAIL_FROM is still the example value.")
    secrets = {
        "DB_APP_PASSWORD": settings.db_app_password,
        "S3_SECRET_KEY": settings.s3_secret_key,
        "JWT_SECRET": settings.jwt_secret,
    }
    problems += [
        f"{name} is still the example value."
        for name, secret in secrets.items()
        if secret and _PLACEHOLDER in secret.get_secret_value()
    ]
    return problems


def check_production(settings: Settings) -> None:
    if settings.environment != "production":
        return
    problems = find_problems(settings)
    if problems:
        raise RuntimeError("Not safe for production:\n- " + "\n- ".join(problems))
