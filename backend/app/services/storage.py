"""S3-compatible object storage (MinIO locally, AWS S3 in the cloud).

The same boto3 code talks to both; only `S3_ENDPOINT_URL` changes. The bucket is private:
nobody can read a file without a signed URL. The API issues one only after checking the user's
access, and it expires after a minute.

Run `python -m app.services.storage` to create the bucket if it does not exist (the `migrate`
container does this on startup).
"""

import logging
import time
from functools import lru_cache
from typing import BinaryIO
from urllib.parse import quote

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)


def create_s3_client(
    settings: Settings, *, timeout_seconds: float | None = None, public: bool = False
) -> BaseClient:
    config = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},  # MinIO needs path-style URLs
        connect_timeout=timeout_seconds or 10,
        read_timeout=timeout_seconds or 60,
        retries={"max_attempts": 1 if timeout_seconds else 3, "mode": "standard"},
    )
    return boto3.client(
        "s3",
        endpoint_url=(public and settings.s3_public_endpoint_url)
        or settings.s3_endpoint_url
        or None,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key.get_secret_value()
        if settings.s3_access_key
        else None,
        aws_secret_access_key=settings.s3_secret_key.get_secret_value()
        if settings.s3_secret_key
        else None,
        config=config,
    )


class DocumentStorage:
    """Stores, deletes and signs links for document files. Callers must check access first."""

    def __init__(self, settings: Settings) -> None:
        self._bucket = settings.s3_bucket
        self._link_seconds = settings.download_url_seconds
        self._client = create_s3_client(settings)
        # Signing is pure computation, so this client never connects to its endpoint.
        self._signer = create_s3_client(settings, public=True)

    def put(self, key: str, body: BinaryIO, content_type: str) -> None:
        try:
            self._client.put_object(
                Bucket=self._bucket, Key=key, Body=body, ContentType=content_type
            )
        except (BotoCoreError, ClientError) as exc:
            raise _unavailable("put", key, exc) from exc

    def get(self, key: str) -> bytes | None:
        """Read a whole file (uploads are limited to 20 MB), or None if it does not exist."""
        try:
            return self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey"}:
                return None
            raise _unavailable("get", key, exc) from exc
        except BotoCoreError as exc:
            raise _unavailable("get", key, exc) from exc

    def delete(self, key: str) -> None:
        """Delete a file. Succeeds if it is already gone, so it is safe to retry."""
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise _unavailable("delete", key, exc) from exc

    def signed_download_url(self, key: str, filename: str, content_type: str) -> str:
        # "attachment" makes the browser save the file instead of running or displaying it.
        # filename* carries any Unicode name, percent-encoded so it cannot inject headers.
        disposition = (
            f"attachment; filename=\"document\"; filename*=UTF-8''{quote(filename, safe='')}"
        )
        return self._signer.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ResponseContentDisposition": disposition,
                "ResponseContentType": content_type,
            },
            ExpiresIn=self._link_seconds,
        )


def _unavailable(operation: str, key: str, exc: Exception) -> ServiceUnavailableError:
    logger.error(
        "storage operation failed",
        extra={"operation": operation, "storage_key": key, "error": type(exc).__name__},
    )
    return ServiceUnavailableError(
        "storage_unavailable", "File storage is temporarily unavailable. Please try again."
    )


@lru_cache
def get_storage() -> DocumentStorage:
    """FastAPI dependency. Cached: creating boto3 clients is slow, and they are thread-safe."""
    return DocumentStorage(get_settings())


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
