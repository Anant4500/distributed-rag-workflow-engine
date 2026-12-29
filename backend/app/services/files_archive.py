"""All uploaded files as one tar archive, for backups and for moving to another server.

    python -m app.services.files_archive save > files.tar
    python -m app.services.files_archive load < files.tar

It uses the S3 API, not the folders of MinIO, so an archive also fits another storage, and may be
written while the app runs.
"""

import io
import re
import sys
import tarfile
from typing import BinaryIO

from botocore.client import BaseClient

from app.core.config import get_settings
from app.services.storage import create_s3_client, ensure_bucket_with_retry

# As written by app/services/documents.py. Nothing else may come out of an archive.
_KEY = re.compile(r"organizations/[0-9a-f-]{36}/documents/[0-9a-f-]{36}")
_CONTENT_TYPE = "EVIDOC.content_type"


def save(client: BaseClient, bucket: str, target: BinaryIO) -> int:
    count = 0
    with tarfile.open(fileobj=target, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for item in page.get("Contents", []):
                stored = client.get_object(Bucket=bucket, Key=item["Key"])
                info = tarfile.TarInfo(item["Key"])
                info.size = stored["ContentLength"]
                info.mtime = int(stored["LastModified"].timestamp())
                info.pax_headers = {_CONTENT_TYPE: stored["ContentType"]}
                archive.addfile(info, stored["Body"])
                count += 1
    return count


def load(client: BaseClient, bucket: str, source: BinaryIO) -> int:
    """Files with the same name are replaced, and others stay."""
    count = 0
    with tarfile.open(fileobj=source, mode="r|") as archive:
        for info in archive:
            content = archive.extractfile(info) if _KEY.fullmatch(info.name) else None
            if content is None:
                raise ValueError("This is not an archive of uploaded files.")
            client.put_object(
                Bucket=bucket,
                Key=info.name,
                Body=io.BytesIO(content.read()),  # at most 20 MB each
                ContentType=info.pax_headers.get(_CONTENT_TYPE, "application/octet-stream"),
            )
            count += 1
    return count


if __name__ == "__main__":
    if sys.argv[1:] not in (["save"], ["load"]):
        sys.exit("Usage: python -m app.services.files_archive save|load")
    _settings = get_settings()
    ensure_bucket_with_retry(_settings)
    _client = create_s3_client(_settings)
    if sys.argv[1] == "save":
        _count = save(_client, _settings.s3_bucket, sys.stdout.buffer)
    else:
        _count = load(_client, _settings.s3_bucket, sys.stdin.buffer)
    print(f"{_count} files", file=sys.stderr)  # not into the archive
