from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import text

from app.core.config import get_settings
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
