"""Requests that no person would send: from strangers, in large numbers, or with strange characters.

Found in the security audit of January 2027, see docs/security.md.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette import formparsers

from app.core.config import get_settings
from app.main import create_app
from app.services import readiness
from tests.conftest import PASSWORD

# A browser sends this if a website cuts a text in the middle of an emoji.
HALF_EMOJI = b"\\ud83d"


@pytest.fixture
def http() -> TestClient:
    """A stranger. Errors of the server arrive as an answer with the status 500."""
    return TestClient(create_app(), raise_server_exceptions=False)


@pytest.fixture
def saved_files(monkeypatch) -> list:
    """Every file that is saved while a request arrives."""
    files, original = [], formparsers.SpooledTemporaryFile

    def counting(*args, **kwargs):
        files.append(original(*args, **kwargs))
        return files[-1]

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", counting)
    return files


class TestUploadsFromStrangers:
    URL = f"/api/v1/organizations/{uuid4()}/documents"
    FILE = {"file": ("a.txt", b"a" * 150_000)}

    def _expired(self) -> str:
        then = datetime.now(UTC) - timedelta(hours=1)
        claims = {"sub": str(uuid4()), "iss": "rag-engine", "iat": then, "exp": then}
        return jwt.encode(claims, get_settings().jwt_signing_key, algorithm="HS256")

    def test_nothing_is_saved(self, http, saved_files) -> None:
        for header, code in {
            None: "not_authenticated",
            "Basic YTpi": "not_authenticated",
            "Bearer": "not_authenticated",
            "Bearer not-a-token": "invalid_token",
            f"Bearer {self._expired()}": "invalid_token",
        }.items():
            headers = {"Authorization": header} if header else {}
            response = http.post(self.URL, files=self.FILE, headers=headers)
            assert (response.status_code, response.json()["code"]) == (401, code), header
            assert response.headers["WWW-Authenticate"] == "Bearer"
        assert saved_files == []

    def test_all_of_it_is_read(self, http) -> None:
        """Otherwise a browser shows an error of the connection, and the website cannot see that it
        only has to renew its session."""
        read = 0

        def body():
            nonlocal read
            for _ in range(10):
                yield b"a" * 10_000
                read += 1

        headers = {"Content-Type": "multipart/form-data; boundary=x"}
        assert http.post(self.URL, content=body(), headers=headers).status_code == 401
        assert read == 10

    def test_but_not_without_end(self, http) -> None:
        endless = (b"a" * 50_000 for _ in range(100))
        headers = {"Content-Type": "Multipart/Form-Data; boundary=x"}
        response = http.post(self.URL, content=endless, headers=headers)
        assert (response.status_code, response.json()["code"]) == (413, "request_too_large")

    @pytest.mark.integration
    def test_members_of_the_app_are_not_affected(self, tenants, bucket, saved_files) -> None:
        url = f"/api/v1/organizations/{tenants.org_a}/documents"
        assert tenants.alice.http.post(url, files=self.FILE).status_code == 201
        assert len(saved_files) == 1


class TestStrangeCharacters:
    JSON = {"Content-Type": "application/json"}

    @pytest.mark.parametrize(
        "body",
        [b'{"email": "%s", "password": "x"}' % HALF_EMOJI, b"\xff\xfe", b'{"email": "\\u0000"}'],
    )
    def test_are_a_mistake_of_the_sender(self, http, body) -> None:
        for headers in (self.JSON, {"Content-Type": "text/plain"}):
            response = http.post("/api/v1/auth/login", content=body, headers=headers)
            assert response.status_code in (400, 422), headers
            assert response.json()["detail"]

    def test_the_answer_is_the_usual_one(self, http) -> None:
        response = http.post("/api/v1/auth/login", json={"email": "näh", "password": "x"})
        (problem,) = response.json()["detail"]
        assert (problem["loc"], problem["input"]) == (["body", "email"], "näh")

    @pytest.mark.integration
    def test_are_left_out_of_own_texts(self, tenants) -> None:
        http, base = tenants.alice.http, f"/api/v1/organizations/{tenants.org_a}"
        body = b'{"title": "Leave\\u0000 %s"}' % HALF_EMOJI
        chat = http.post(f"{base}/conversations", content=body, headers=self.JSON)
        assert (chat.status_code, chat.json()["title"]) == (201, "Leave")

        messages = f"{base}/conversations/{chat.json()['id']}/messages"
        body = b'{"question": "How many\\u0000 days? %s"}' % HALF_EMOJI
        asked = http.post(messages, content=body, headers=self.JSON)
        assert (asked.status_code, asked.json()[0]["content"]) == (201, "How many days?")

        # What is left must still follow the other rules.
        for empty in ("\x00", " \x00 "):
            assert http.post(f"{base}/conversations", json={"title": empty}).status_code == 422
            assert http.post(messages, json={"question": empty}).status_code == 422

        found = http.get(f"{base}/documents", params={"search": "a\x00b"})
        assert found.json() == {"items": [], "total": 0}

    @pytest.mark.integration
    @pytest.mark.parametrize("name", ["Acme\u202egnp.exe", "Ac\u200bme", "Acme\nCorp", "Ac\x00me"])
    def test_names_of_organizations_look_like_what_they_are(self, tenants, name) -> None:
        """Others see them, for example in an invitation."""
        response = tenants.alice.http.post("/api/v1/organizations", json={"name": name})
        assert response.status_code == 422
        assert "cannot be shown" in response.json()["detail"][0]["msg"]

    @pytest.mark.integration
    @pytest.mark.parametrize("name", ["Müller & Söhne", "株式会社", "क्\u200dष Labs", "Acme 🚀"])
    def test_real_names_are_possible(self, tenants, name) -> None:
        response = tenants.alice.http.post("/api/v1/organizations", json={"name": name})
        assert (response.status_code, response.json()["name"]) == (201, name)


class TestStatus:
    """Anybody may ask for it, and each check opens new connections."""

    def test_many_at_once_cause_one_check(self, http, monkeypatch) -> None:
        checks = []

        def slow(_settings) -> None:
            checks.append(1)
            sleep(0.1)

        monkeypatch.setattr(readiness, "CHECKS", {"postgres": slow})
        with ThreadPoolExecutor(20) as pool:
            answers = list(pool.map(lambda _: http.get("/ready").status_code, range(60)))
        assert answers == [200] * 60
        assert len(checks) == 1

    def test_a_change_is_seen_soon(self, http, monkeypatch) -> None:
        def broken(_settings) -> None:
            raise ConnectionError

        monkeypatch.setattr(readiness, "REUSED_SECONDS", 0.05)
        monkeypatch.setattr(readiness, "CHECKS", {"postgres": lambda _settings: None})
        assert http.get("/ready").status_code == 200
        monkeypatch.setattr(readiness, "CHECKS", {"postgres": broken})
        sleep(0.1)
        assert http.get("/ready").status_code == 503


@pytest.mark.integration
def test_signing_in_still_works_many_at_once(new_user) -> None:
    """Only one password is calculated at a time, but everybody gets their turn."""
    alice = new_user("alice")
    body = {"email": alice.email, "password": PASSWORD}
    with ThreadPoolExecutor(12) as pool:
        answers = pool.map(lambda _: alice.http.post("/api/v1/auth/login", json=body), range(24))
        assert {answer.status_code for answer in answers} == {200}
