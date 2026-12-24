import io
import re
import time
import urllib.request
from urllib.error import HTTPError
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.db.session import get_sessionmaker, tenant_session
from app.models import Role
from app.security.dependencies import OrgContext
from app.services import documents as service
from app.services.storage import DocumentStorage, get_storage

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("bucket")]

PDF = b"%PDF-1.7\nconfidential plans of Org A"


def _url(org: str, document: str = "", action: str = "") -> str:
    return "/".join(p for p in (f"/api/v1/organizations/{org}/documents", document, action) if p)


def _upload(user, org: str, content: bytes = PDF, name: str = "plan.pdf"):
    return user.http.post(_url(org), files={"file": (name, content)})


def _key(org: str, document: str) -> str:
    return f"organizations/{org}/documents/{document}"


def _stored(bucket, org: str, document: str) -> bytes | None:
    try:
        key = _key(org, document)
        return bucket.get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()
    except ClientError:
        return None


def _open(url: str):
    return urllib.request.urlopen(url, timeout=10)  # noqa: S310 (our own signed link)


@pytest.fixture
def doc_a(tenants) -> str:
    """A document that belongs to Org A."""
    response = _upload(tenants.alice, tenants.org_a)
    assert response.status_code == 201, response.text
    return response.json()["id"]


# --- Normal use -----------------------------------------------------------------------------------


def test_upload_stores_the_file_and_lists_it(tenants, doc_a, bucket) -> None:
    assert _stored(bucket, tenants.org_a, doc_a) == PDF
    listing = tenants.alice.http.get(_url(tenants.org_a)).json()
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["filename"] == "plan.pdf"
    assert item["size_bytes"] == len(PDF)
    assert item["status"] == "uploaded"
    assert item["uploaded_by_name"] == "Alice"
    assert item["uploaded_by_email"] == "alice@example.com"
    assert "storage_key" not in item


def test_listing_is_paginated_newest_first(tenants) -> None:
    for number in range(3):
        _upload(tenants.alice, tenants.org_a, f"note {number}".encode(), f"{number}.txt")
    page = tenants.alice.http.get(_url(tenants.org_a), params={"limit": 2, "offset": 1}).json()
    assert [item["filename"] for item in page["items"]] == ["1.txt", "0.txt"]
    assert page["total"] == 3


def test_search_by_file_name(tenants) -> None:
    for name in ("Travel_Policy.txt", "travel 100%.txt", "Holidays.txt"):
        _upload(tenants.alice, tenants.org_a, name.encode(), name)
    _upload(tenants.bob, tenants.org_b, b"of another organization", "travel of bob.txt")

    def found(search: str, **page: int) -> tuple[list[str], int]:
        params = {"search": search, **page}
        response = tenants.alice.http.get(_url(tenants.org_a), params=params)
        assert response.status_code == 200, response.text
        return [item["filename"] for item in response.json()["items"]], response.json()["total"]

    assert found(" TRAVEL ") == (["travel 100%.txt", "Travel_Policy.txt"], 2)
    assert found("travel", limit=1, offset=1) == (["Travel_Policy.txt"], 2)  # counts all of them
    # Wildcards of the database are ordinary characters here.
    assert found("%") == (["travel 100%.txt"], 1)
    assert found("l_p") == (["Travel_Policy.txt"], 1)
    assert found("bob") == ([], 0)
    assert found("") == (["Holidays.txt", "travel 100%.txt", "Travel_Policy.txt"], 3)


def test_signed_link_downloads_with_the_original_name(tenants) -> None:
    document = _upload(tenants.alice, tenants.org_a, name="अहवाल 2026.pdf").json()["id"]
    link = tenants.alice.http.post(_url(tenants.org_a, document, "download")).json()["url"]
    with _open(link) as response:
        assert response.read() == PDF
        disposition = response.headers["Content-Disposition"]
    assert disposition.startswith("attachment;")  # saved, never rendered in the browser
    assert "filename*=UTF-8''%E0%A4%85" in disposition


def test_same_content_twice_is_refused_until_deleted(tenants, doc_a) -> None:
    again = _upload(tenants.alice, tenants.org_a, name="copy.pdf")
    assert again.status_code == 409
    assert 'uploaded as "plan.pdf"' in again.json()["detail"]
    tenants.alice.http.delete(_url(tenants.org_a, doc_a))
    assert _upload(tenants.alice, tenants.org_a).status_code == 201


def test_bad_file_is_rejected_and_leaves_nothing(tenants) -> None:
    response = _upload(tenants.alice, tenants.org_a, b"MZ program", "fake.pdf")
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_content"
    assert tenants.alice.http.get(_url(tenants.org_a)).json()["total"] == 0


# --- Size limits ----------------------------------------------------------------------------------


def test_file_just_over_the_limit(tenants) -> None:
    content = b"a" * (get_settings().max_upload_bytes + 1)
    response = _upload(tenants.alice, tenants.org_a, content, "big.txt")
    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"


def test_huge_request_is_refused_from_its_header(tenants) -> None:
    response = _upload(tenants.alice, tenants.org_a, b"a" * 400_000, "big.txt")
    assert response.status_code == 413
    assert response.json()["code"] == "request_too_large"


def test_huge_request_without_a_length_is_cut_off(tenants) -> None:
    sent = 0

    def endless():
        nonlocal sent
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for _ in range(100):
            sent += 1
            yield b"a" * 50_000

    response = tenants.alice.http.post(
        _url(tenants.org_a),
        content=endless(),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert response.status_code == 413


def test_huge_json_body_is_refused(tenants) -> None:
    response = tenants.alice.http.post("/api/v1/organizations", json={"name": "a" * 1_100_000})
    assert response.status_code == 413


# --- Tenant isolation -----------------------------------------------------------------------------


def test_other_tenant_cannot_list_open_download_delete_or_upload(tenants, doc_a, bucket) -> None:
    bob, org_a, org_b = tenants.bob, tenants.org_a, tenants.org_b
    attempts = [
        bob.http.get(_url(org_a)),
        _upload(bob, org_a, b"planted", "x.txt"),
        bob.http.get(_url(org_a, doc_a)),
        bob.http.post(_url(org_a, doc_a, "download")),
        bob.http.delete(_url(org_a, doc_a)),
        # Through Bob's own organization, where he really is the owner:
        bob.http.get(_url(org_b, doc_a)),
        bob.http.post(_url(org_b, doc_a, "download")),
        bob.http.delete(_url(org_b, doc_a)),
    ]
    assert [response.status_code for response in attempts] == [404] * 8
    assert bob.http.get(_url(org_b)).json() == {"items": [], "total": 0}
    assert _stored(bucket, org_a, doc_a) == PDF


def test_same_file_in_two_tenants_reveals_nothing(tenants, doc_a) -> None:
    assert _upload(tenants.bob, tenants.org_b).status_code == 201


def test_database_hides_and_protects_other_tenants_documents(tenants, doc_a, owner_engine) -> None:
    with get_sessionmaker()() as db:
        assert db.execute(text("SELECT count(*) FROM documents")).scalar_one() == 0
    with tenant_session(UUID(tenants.org_b)) as db:
        assert db.execute(text("SELECT count(*) FROM documents")).scalar_one() == 0
        assert db.execute(text("UPDATE documents SET filename = 'x'")).rowcount == 0
        assert db.execute(text("DELETE FROM documents")).rowcount == 0
        db.commit()
    with tenant_session(UUID(tenants.org_b)) as db, pytest.raises(DBAPIError, match="row-level"):
        db.execute(
            text(
                "INSERT INTO documents (id, organization_id, storage_key, filename, mime_type, "
                "size_bytes, checksum) VALUES (:id, :org, 'k', 'f', 'm', 1, 'c')"
            ),
            {"id": uuid4(), "org": tenants.org_a},
        )
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT filename FROM documents")).scalar_one() == "plan.pdf"


def test_files_need_an_untampered_unexpired_signature(tenants, doc_a) -> None:
    other = _upload(tenants.alice, tenants.org_a, b"second", "b.txt").json()["id"]
    link = tenants.alice.http.post(_url(tenants.org_a, doc_a, "download")).json()["url"]
    short = get_settings().model_copy(update={"download_url_seconds": 1})
    expired = DocumentStorage(short).signed_download_url(
        _key(tenants.org_a, doc_a), "plan.pdf", "application/pdf"
    )
    time.sleep(2.1)
    for url in (
        link.split("?")[0],  # no signature
        link.replace(doc_a, other),  # signature of a different file
        re.sub(r"X-Amz-Expires=\d+", "X-Amz-Expires=9999", link),  # extended lifetime
        expired,
    ):
        with pytest.raises(HTTPError) as excinfo:
            _open(url)
        assert excinfo.value.code == 403


# --- Roles ----------------------------------------------------------------------------------------


@pytest.fixture
def team(new_user):
    """An organization with one person for each role."""
    people = {role: new_user(role) for role in ("owner", "admin", "editor", "member")}
    org = people["owner"].create_org("Acme")
    for role in ("admin", "editor", "member"):
        assert people["owner"].add_member(org, people[role].email, role).status_code == 201
    return org, people


@pytest.mark.parametrize("role", ["editor", "admin", "owner"])
def test_editors_and_above_manage_all_documents(team, role) -> None:
    org, people = team
    someone, other = people[role], people["admin" if role == "owner" else "owner"]
    own = _upload(someone, org, b"mine", "mine.txt")
    foreign = _upload(other, org, b"from somebody else", "other.txt")
    assert own.status_code == foreign.status_code == 201
    listed = someone.http.get(_url(org)).json()["items"]
    assert [document["can_manage"] for document in listed] == [True, True]
    for document in (own, foreign):
        assert someone.http.delete(_url(org, document.json()["id"])).status_code == 204


def test_members_only_use_documents(team, owner_engine) -> None:
    org, people = team
    member = people["member"]
    document = _upload(people["editor"], org, b"the rules", "rules.txt").json()["id"]

    refused = _upload(member, org, b"trash", "trash.txt")
    assert (refused.status_code, refused.json()["code"]) == (403, "insufficient_role")
    assert member.http.delete(_url(org, document)).status_code == 403
    assert member.http.post(f"{_url(org, document)}/retry").status_code == 403
    # But they read it, download it and see who has added it.
    (listed,) = member.http.get(_url(org)).json()["items"]
    assert (listed["filename"], listed["can_manage"]) == ("rules.txt", False)
    assert member.http.post(f"{_url(org, document)}/download").status_code == 200
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT filename FROM documents")).scalars().all() == ["rules.txt"]


def test_a_new_role_counts_at_once(team) -> None:
    """The owner makes somebody an editor, and takes it back. No new sign-in is needed."""
    org, people = team
    owner, member = people["owner"], people["member"]
    url = f"/api/v1/organizations/{org}/members/{member.id}"
    assert _upload(member, org, b"one", "1.txt").status_code == 403
    assert owner.http.patch(url, json={"role": "editor"}).status_code == 200
    document = _upload(member, org, b"one", "1.txt")
    assert document.status_code == 201
    assert owner.http.patch(url, json={"role": "member"}).status_code == 200
    assert _upload(member, org, b"two", "2.txt").status_code == 403
    # Also what they have added themselves: it belongs to the organization.
    assert member.http.delete(_url(org, document.json()["id"])).status_code == 403


def test_the_service_checks_the_role_itself(team) -> None:
    """A second layer, in case a new route forgets it."""
    org, people = team
    document = UUID(_upload(people["owner"], org, b"the rules", "rules.txt").json()["id"])
    member = OrgContext(UUID(org), people["member"].id, Role.MEMBER)
    storage = DocumentStorage(get_settings())
    with tenant_session(member.organization_id, member.user_id) as db:
        new = {"stream": io.BytesIO(b"x"), "filename": "x.txt", "content_type": "text/plain"}
        with pytest.raises(ForbiddenError):
            service.upload_document(db, storage, member, **new, max_bytes=100)
        with pytest.raises(ForbiddenError):
            service.retry_document(db, member, document)
        with pytest.raises(ForbiddenError):
            service.delete_document(db, storage, member, document)


# --- Failures between database and storage --------------------------------------------------------


class _BrokenClient:
    def _fail(self, **_kwargs):
        raise EndpointConnectionError(endpoint_url="http://secret-internal-host")

    put_object = delete_object = _fail


@pytest.fixture
def broken_storage(tenants):
    storage = DocumentStorage(get_settings())
    storage._client = _BrokenClient()
    overrides = tenants.alice.http.app.dependency_overrides

    def switch(broken: bool) -> None:
        overrides.clear()
        if broken:
            overrides[get_storage] = lambda: storage

    yield switch
    overrides.clear()


def test_failed_upload_leaves_no_document_and_can_be_retried(tenants, broken_storage) -> None:
    broken_storage(True)
    response = _upload(tenants.alice, tenants.org_a)
    assert response.status_code == 503
    assert "secret-internal-host" not in response.text
    assert tenants.alice.http.get(_url(tenants.org_a)).json()["total"] == 0
    broken_storage(False)
    assert _upload(tenants.alice, tenants.org_a).status_code == 201


def test_failed_delete_keeps_the_document_and_can_be_retried(
    tenants, doc_a, bucket, broken_storage
) -> None:
    broken_storage(True)
    assert tenants.alice.http.delete(_url(tenants.org_a, doc_a)).status_code == 503
    assert tenants.alice.http.get(_url(tenants.org_a, doc_a)).status_code == 200
    broken_storage(False)
    assert tenants.alice.http.delete(_url(tenants.org_a, doc_a)).status_code == 204
    assert _stored(bucket, tenants.org_a, doc_a) is None


def test_document_actions_are_audited(tenants, doc_a, owner_engine) -> None:
    tenants.alice.http.post(_url(tenants.org_a, doc_a, "download"))
    tenants.alice.http.delete(_url(tenants.org_a, doc_a))
    with owner_engine.connect() as conn:
        actions = conn.execute(
            text("SELECT action FROM audit_logs WHERE resource_id = :id ORDER BY created_at"),
            {"id": doc_a},
        ).scalars()
        assert list(actions) == ["document.uploaded", "document.download", "document.deleted"]
