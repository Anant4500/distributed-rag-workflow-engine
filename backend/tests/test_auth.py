from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.security import passwords
from app.security.passwords import hash_password
from app.services import auth
from tests.conftest import PASSWORD

pytestmark = pytest.mark.integration

AUTH = "/api/v1/auth"
ME = "/api/v1/users/me"


def _token(**overrides) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(uuid4()), "iss": "rag-engine", "iat": now}
    claims["exp"] = now + timedelta(minutes=5)
    key = overrides.pop("key", get_settings().jwt_signing_key)
    algorithm = overrides.pop("algorithm", "HS256")
    return jwt.encode(claims | overrides, key, algorithm=algorithm)


def test_register_then_read_own_profile(new_user) -> None:
    alice = new_user("alice")
    body = alice.http.get(ME).json()
    assert body["email"] == "alice@example.com"
    assert "password" not in str(body)


def test_password_is_stored_as_an_argon2_hash(new_user, owner_engine) -> None:
    new_user("alice")
    with owner_engine.connect() as conn:
        stored = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_email_is_unique_regardless_of_case(new_user) -> None:
    alice = new_user("alice")
    response = alice.http.post(
        f"{AUTH}/register",
        json={"name": "Alice", "email": "ALICE@example.com", "password": PASSWORD},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_short_password_is_rejected(client, clean_db) -> None:
    person = {"name": "Alice", "email": "a@example.com", "password": "short"}
    response = client.post(f"{AUTH}/register", json=person)
    assert response.status_code == 422


def test_wrong_password_and_unknown_email_look_identical(new_user) -> None:
    alice = new_user("alice")
    wrong = alice.http.post(f"{AUTH}/login", json={"email": alice.email, "password": "nope"})
    unknown = alice.http.post(f"{AUTH}/login", json={"email": "x@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_is_case_insensitive_on_email(new_user) -> None:
    alice = new_user("alice")
    response = alice.http.post(
        f"{AUTH}/login", json={"email": "Alice@Example.com", "password": PASSWORD}
    )
    assert response.status_code == 200


def test_refresh_cookie_is_locked_down_and_token_not_in_body(new_user) -> None:
    alice = new_user("alice")
    response = alice.http.post(f"{AUTH}/login", json={"email": alice.email, "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1/auth" in cookie
    assert alice.http.cookies["refresh_token"] not in response.text


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: "garbage", id="garbage"),
        pytest.param(lambda: _token(key="y" * 40), id="signed-with-another-key"),
        pytest.param(lambda: _token(exp=datetime.now(UTC) - timedelta(1)), id="expired"),
        pytest.param(lambda: _token(iss="someone-else"), id="wrong-issuer"),
        pytest.param(lambda: _token(key=None, algorithm="none"), id="alg-none"),
        pytest.param(lambda: _token(sub="not-a-uuid"), id="bad-subject"),
        pytest.param(lambda: _token(), id="valid-signature-unknown-user"),
    ],
)
def test_invalid_access_tokens_are_rejected(client, clean_db, token) -> None:
    response = client.get(ME, headers={"Authorization": f"Bearer {token()}"})
    assert response.status_code == 401


def test_missing_token_is_rejected(client) -> None:
    assert client.get(ME).status_code == 401


def test_deactivated_user_loses_access_immediately(new_user, owner_engine) -> None:
    alice = new_user("alice")
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false"))
    assert alice.http.get(ME).status_code == 401
    assert alice.http.post(f"{AUTH}/refresh").status_code == 401


def test_refresh_rotates_the_token(new_user) -> None:
    alice = new_user("alice")
    before = alice.http.cookies["refresh_token"]
    response = alice.http.post(f"{AUTH}/refresh")
    assert response.status_code == 200
    assert alice.http.cookies["refresh_token"] != before
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert alice.http.get(ME, headers=headers).status_code == 200


def test_reusing_an_old_refresh_token_revokes_the_whole_session(new_user, owner_engine) -> None:
    alice = new_user("alice")
    stolen = alice.http.cookies["refresh_token"]
    assert alice.http.post(f"{AUTH}/refresh").status_code == 200
    current = alice.http.cookies["refresh_token"]
    with owner_engine.begin() as conn:  # move past the few seconds allowed for two-tab races
        conn.execute(text("UPDATE refresh_tokens SET used_at = used_at - interval '1 minute'"))

    for token in (stolen, current):  # the thief is refused AND the live session is ended
        alice.http.cookies.clear()
        response = alice.http.post(f"{AUTH}/refresh", headers={"Cookie": f"refresh_token={token}"})
        assert response.status_code == 401


def test_two_tabs_refreshing_together_both_stay_signed_in(new_user) -> None:
    alice = new_user("alice")
    shared = {"Cookie": f"refresh_token={alice.http.cookies['refresh_token']}"}
    alice.http.cookies.clear()
    assert alice.http.post(f"{AUTH}/refresh", headers=shared).status_code == 200
    alice.http.cookies.clear()
    assert alice.http.post(f"{AUTH}/refresh", headers=shared).status_code == 200


def test_logout_ends_the_session(new_user) -> None:
    alice = new_user("alice")
    token = alice.http.cookies["refresh_token"]
    assert alice.http.post(f"{AUTH}/logout").status_code == 204
    assert "refresh_token" not in alice.http.cookies
    response = alice.http.post(f"{AUTH}/refresh", headers={"Cookie": f"refresh_token={token}"})
    assert response.status_code == 401


def test_refresh_tokens_are_stored_hashed(new_user, owner_engine) -> None:
    alice = new_user("alice")
    with owner_engine.connect() as conn:
        stored = conn.execute(text("SELECT token_hash FROM refresh_tokens")).scalar_one()
    assert stored != alice.http.cookies["refresh_token"]


# --- A new password ends every session ------------------------------------------------------------

NEW_PASSWORD = "another-long-password"


def _change_password(user, **kwargs) -> int:
    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    return user.http.post(f"{AUTH}/password", json=body, **kwargs).status_code


def _second_browser(user) -> TestClient:
    """Somebody who knows the password, or has copied the cookie."""
    http = TestClient(user.http.app)
    body = {"email": user.email, "password": PASSWORD}
    assert http.post(f"{AUTH}/login", json=body).status_code == 200
    return http


def test_a_session_that_is_renewed_during_a_password_change_ends_too(new_user, monkeypatch) -> None:
    alice = new_user("alice")
    thief = _second_browser(alice)
    issue, changes = auth._issue, []

    with ThreadPoolExecutor(1) as pool:

        def slow_issue(*args, **kwargs):
            """The thief's old token is checked. Now, before the new one is stored, Alice changes
            her password: it must wait, or end the new session as well."""
            monkeypatch.setattr(auth, "_issue", issue)
            changes.append(pool.submit(_change_password, alice))
            wait(changes, timeout=1)
            return issue(*args, **kwargs)

        monkeypatch.setattr(auth, "_issue", slow_issue)
        thief.post(f"{AUTH}/refresh")
        assert changes[0].result(timeout=20) == 200
    assert thief.post(f"{AUTH}/refresh").status_code == 401
    assert alice.http.post(f"{AUTH}/refresh").status_code == 200


def test_the_old_password_opens_no_session_during_a_password_change(new_user, monkeypatch) -> None:
    alice = new_user("alice")
    verify = auth.verify_password

    def slow_verify(password_hash, password):
        """The old password was right a moment ago. Before the session begins, it is changed."""
        monkeypatch.setattr(auth, "verify_password", verify)
        is_right = verify(password_hash, password)
        assert _change_password(alice) == 200
        return is_right

    monkeypatch.setattr(auth, "verify_password", slow_verify)
    thief = TestClient(alice.http.app)
    body = {"email": alice.email, "password": PASSWORD}
    response = thief.post(f"{AUTH}/login", json=body)
    assert (response.status_code, response.json()["code"]) == (401, "invalid_credentials")
    assert thief.post(f"{AUTH}/refresh").status_code == 401
    assert alice.http.post(f"{AUTH}/refresh").status_code == 200


def test_a_reset_wins_over_a_change_with_the_old_password(new_user, sql, monkeypatch) -> None:
    """Somebody knows the old password, and is signed in. Meanwhile, its owner resets it."""
    alice = new_user("alice")
    verify = auth.verify_password

    def slow_verify(password_hash, password):
        monkeypatch.setattr(auth, "verify_password", verify)
        is_right = verify(password_hash, password)
        sql("UPDATE users SET password_hash = :new", new=hash_password("chosen-by-the-owner"))
        return is_right

    monkeypatch.setattr(auth, "verify_password", slow_verify)
    assert _change_password(alice) == 403
    body = {"email": alice.email, "password": "chosen-by-the-owner"}
    assert TestClient(alice.http.app).post(f"{AUTH}/login", json=body).status_code == 200


def test_a_session_that_is_renewed_while_signing_out_ends_too(new_user, monkeypatch) -> None:
    alice = new_user("alice")
    copied = {"Cookie": f"refresh_token={alice.http.cookies['refresh_token']}"}
    thief = TestClient(alice.http.app)
    issue, sign_outs = auth._issue, []

    with ThreadPoolExecutor(1) as pool:

        def slow_issue(*args, **kwargs):
            monkeypatch.setattr(auth, "_issue", issue)
            sign_outs.append(pool.submit(alice.http.post, f"{AUTH}/logout"))
            wait(sign_outs, timeout=1)
            return issue(*args, **kwargs)

        monkeypatch.setattr(auth, "_issue", slow_issue)
        assert thief.post(f"{AUTH}/refresh", headers=copied).status_code == 200
        assert sign_outs[0].result(timeout=20).status_code == 204
    assert thief.post(f"{AUTH}/refresh").status_code == 401


def test_only_one_password_is_calculated_at_a_time(monkeypatch) -> None:
    """Each needs 64 MB, so many at the same moment would use up the memory of the server."""
    now = most = 0

    class SlowHasher:
        def verify(self, *_args):
            nonlocal now, most
            now += 1
            most = max(most, now)
            sleep(0.01)
            now -= 1

    monkeypatch.setattr(passwords, "_hasher", SlowHasher())
    with ThreadPoolExecutor(20) as pool:
        assert all(pool.map(lambda _: passwords.verify_password("hash", "password"), range(20)))
    assert most == 1
