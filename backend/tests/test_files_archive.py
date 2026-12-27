"""Backups of the uploaded files."""

import io
import tarfile
import uuid

import pytest

from app.core.config import get_settings
from app.services.files_archive import load, save
from app.services.storage import create_s3_client, ensure_bucket

pytestmark = pytest.mark.integration


@pytest.fixture
def client():
    return create_s3_client(get_settings())


@pytest.fixture
def empty_bucket(client, monkeypatch):
    """Of its own: the other tests put files into the usual one."""

    def create() -> str:
        name = f"archive-{uuid.uuid4().hex[:12]}-test"
        with monkeypatch.context() as patch:
            patch.setattr(get_settings(), "s3_bucket", name)
            ensure_bucket(get_settings())
        created.append(name)
        return name

    created: list[str] = []
    yield create
    for name in created:
        for item in client.list_objects_v2(Bucket=name).get("Contents", []):
            client.delete_object(Bucket=name, Key=item["Key"])
        client.delete_bucket(Bucket=name)


def new_key() -> str:
    return f"organizations/{uuid.uuid4()}/documents/{uuid.uuid4()}"


def test_files_come_back_as_they_were(client, empty_bucket) -> None:
    old, new = empty_bucket(), empty_bucket()
    files = {
        new_key(): (b"%PDF" + bytes(range(256)) * 5000, "application/pdf"),
        new_key(): (b"", "text/plain"),
    }
    for key, (body, kind) in files.items():
        client.put_object(Bucket=old, Key=key, Body=body, ContentType=kind)

    archive = io.BytesIO()
    assert save(client, old, archive) == 2
    archive.seek(0)
    assert load(client, new, archive) == 2

    for key, (body, kind) in files.items():
        stored = client.get_object(Bucket=new, Key=key)
        assert (stored["Body"].read(), stored["ContentType"]) == (body, kind)


@pytest.mark.parametrize("name", ["../etc/passwd", "organizations/x/documents/y", "notes.txt"])
def test_a_foreign_archive_is_refused(client, empty_bucket, name) -> None:
    bucket = empty_bucket()
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        info = tarfile.TarInfo(name)
        info.size = 4
        tar.addfile(info, io.BytesIO(b"text"))
    archive.seek(0)
    with pytest.raises(ValueError, match="not an archive"):
        load(client, bucket, archive)
    assert "Contents" not in client.list_objects_v2(Bucket=bucket)
