"""S3-compatible object storage (MinIO locally, AWS S3 in the cloud).

The same boto3 code talks to both; only `S3_ENDPOINT_URL` changes. The bucket is private:
files are never served directly to browsers. From Week 3 downloads go through the API, which
checks the user's access first and then issues a short-lived signed URL.

Run `python -m app.services.storage` to create the bucket if it does not exist (the `migrate`
container does this on startup).
"""

import logging
import time

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


def create_s3_client(settings: Settings, *, timeout_seconds: float | None = None) -> BaseClient:
    config = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},  # MinIO needs path-style URLs
        connect_timeout=timeout_seconds or 10,
        read_timeout=timeout_seconds or 60,
        retries={"max_attempts": 1 if timeout_seconds else 3, "mode": "standard"},
    )
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key.get_secret_value()
        if settings.s3_access_key
        else None,
        aws_secret_access_key=settings.s3_secret_key.get_secret_value()
        if settings.s3_secret_key
        else None,
        config=config,
    )


def ensure_bucket(settings: Settings) -> bool:
    """Create the document bucket if missing. Returns True if it was created.

    New MinIO buckets have no anonymous-access policy, i.e. they are private. In AWS the bucket
    is created by infrastructure code with "Block Public Access" enabled (Week 11).
    """
    client = create_s3_client(settings)
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
        return False
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in {"404", "NoSuchBucket"}:
            raise
    client.create_bucket(Bucket=settings.s3_bucket)
    return True


def ensure_bucket_with_retry(settings: Settings, *, attempts: int = 15) -> bool:
    """Like ensure_bucket, but waits for the storage service to come up.

    Used at startup, where the storage container may still be booting. Waits 1, 2, 4, 5, 5 ...
    seconds between attempts (about a minute in total) before giving up.
    """
    for attempt in range(1, attempts + 1):
        try:
            return ensure_bucket(settings)
        except (BotoCoreError, ClientError) as exc:
            if attempt == attempts:
                raise
            delay = min(2 ** (attempt - 1), 5)
            logger.info(
                "storage not ready yet, retrying",
                extra={"attempt": attempt, "error": type(exc).__name__, "retry_in_s": delay},
            )
            time.sleep(delay)
    raise AssertionError("unreachable")


if __name__ == "__main__":
    from app.core.logging import setup_logging

    _settings = get_settings()
    setup_logging(_settings.log_level)
    created = ensure_bucket_with_retry(_settings)
    # Note: `extra` keys must not reuse LogRecord attribute names (e.g. "created", "name").
    logger.info(
        "storage bucket ready", extra={"bucket": _settings.s3_bucket, "bucket_created": created}
    )
