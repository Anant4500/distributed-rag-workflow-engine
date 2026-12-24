"""How people join an organization: with an invitation, or by asking. See docs/login-system.md."""

import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.session import get_sessionmaker, set_tenant_context, tenant_session
from app.models import User
from app.security.tokens import hash_secret
from app.services.join_codes import new_join_code, read_join_code
from app.services.joining import take_back_request
from tests.conftest import PASSWORD

NEW_PASSWORD = "another-long-password"


# --- The organization ID --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "prefix"),
    [
        ("Acme Corp", "ACME"),
        ("Al", "AL"),
        ("Müller & Söhne", "MULL"),
        ("42 Things", "THIN"),
        ("株式会社", "ORG"),
        ("7", "ORG"),
    ],
)
def test_the_id_begins_with_the_name(name, prefix) -> None:
    code = new_join_code(name)
    first, *random = code.split("-")
    assert first == prefix
    assert [len(part) for part in random] == [4, 4]
    assert not set("".join(random)) & set("01OIL")
    assert len(code) <= 20
    assert read_join_code(code) == code


def test_ids_are_different() -> None:
    assert len({new_join_code("Acme") for _ in range(1000)}) == 1000


@pytest.mark.parametrize(
    "typed",
    [
        "ACME-7K3P-9QXM",
        "acme-7k3p-9qxm",
        " acme 7k3p 9qxm ",
        "ACME7K3P9QXM",
        "ACME\u20137K3P\u20139QXM",  # a long dash, as some programs make them
        "\uff21CME-7K3P-9QXM",  # a wide letter
    ],
)
def test_the_id_may_be_typed_in_many_ways(typed) -> None:
    assert read_join_code(typed) == "ACME-7K3P-9QXM"


def test_zero_and_one_in_the_first_part_are_letters() -> None:
    assert read_join_code("0r1g-7K3P-9QXM") == "ORIG-7K3P-9QXM"


@pytest.mark.parametrize("typed", ["", "-", "7K3P-9QXM", "ACME", "株式会社"])
def test_too_short_to_be_an_id(typed) -> None:
    assert read_join_code(typed) is None


# --- Helpers --------------------------------------------------------------------------------------


@pytest.fixture
def sql(owner_engine):
    """Run SQL as the owner of the tables, who sees all tenants."""

    def run(statement: str, **params):
        with owner_engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.mappings().all() if result.returns_rows else result.rowcount

    return run


@pytest.fixture
def team(new_user):
    """An organization with an owner, an admin and a member, and somebody who does not belong."""
    owner, admin, member, dave = (new_user(name) for name in ("owner", "admin", "member", "dave"))
    org = owner.create_org("Acme Corp")
    assert owner.add_member(org, admin.email, "admin").status_code == 201
    assert owner.add_member(org, member.email).status_code == 201
    return org, owner, admin, member, dave


def _org(org: str) -> str:
    return f"/api/v1/organizations/{org}"


def _link(inviter, org: str, email: str, role: str = "member") -> str:
    """The secret of a new invitation link."""
    response = inviter.invite(org, email, role=role)
    assert response.status_code == 201, response.text
    (result,) = response.json()
    assert (result["email"], result["result"]) == (email, "invited")
    return result["secret"]


def _register(app, secret: str, code: str, *, name="Erin", password=PASSWORD, **more):
    body = {"secret": secret, "organization_code": code, "name": name, "password": password}
    return TestClient(app).post("/api/v1/invitations/register", json=body | more)


def _look_up(app, secret: str):
    return TestClient(app).post("/api/v1/invitations/look-up", json={"secret": secret})


def _ask(user, code: str):
    return user.http.post("/api/v1/join-requests", json={"organization_code": code})


def _my_requests(user) -> list[tuple[str, str]]:
    response = user.http.get("/api/v1/join-requests")
    assert response.status_code == 200
    assert all(r["organization_color"] == "green" for r in response.json())  # of the first one
    return [(r["organization_name"], r["status"]) for r in response.json()]


def _waiting(user, org: str) -> list[dict]:
    response = user.http.get(f"{_org(org)}/join-requests")
    assert response.status_code == 200, response.text
    return response.json()


def _decide(user, org: str, ids: list[str], accept: bool):
    url = f"{_org(org)}/join-requests/decide"
    return user.http.post(url, json={"request_ids": ids, "accept": accept})


def _roles(user, org: str) -> dict[str, str]:
    return {m["email"]: m["role"] for m in user.http.get(f"{_org(org)}/members").json()}


def _wrong(code: str) -> str:
    return code[:-1] + ("A" if code[-1] != "A" else "B")


# --- Joining with an invitation -------------------------------------------------------------------


@pytest.mark.integration
class TestInvitation:
    def test_a_new_person_joins(self, team) -> None:
        org, owner, *_ = team
        app = owner.http.app
        secret, code = _link(owner, org, "erin@example.com"), owner.join_code(org)

        preview = _look_up(app, secret).json()
        assert preview["organization_name"] == "Acme Corp"
        assert preview["organization_color"] == "green"
        assert (preview["email"], preview["role"]) == ("erin@example.com", "member")
        assert preview["has_account"] is False

        http = TestClient(app)
        body = {
            "secret": secret,
            "organization_code": code.lower().replace("-", " "),
            "name": "  Erin Example ",
            "password": PASSWORD,
        }
        joined = http.post("/api/v1/invitations/register", json=body)
        assert joined.status_code == 201, joined.text
        assert joined.json()["user"]["email"] == "erin@example.com"
        assert joined.json()["user"]["name"] == "Erin Example"
        assert "httponly" in joined.headers["Set-Cookie"].lower()  # signed in, as after a login

        http.headers["Authorization"] = f"Bearer {joined.json()['access_token']}"
        (mine,) = http.get("/api/v1/organizations").json()
        assert (mine["name"], mine["my_role"]) == ("Acme Corp", "member")
        # From now on, email and password are enough.
        login = {"email": "erin@example.com", "password": PASSWORD}
        assert TestClient(app).post("/api/v1/auth/login", json=login).status_code == 200

    def test_somebody_with_an_account_joins(self, team) -> None:
        org, owner, _, _, dave = team
        other = dave.create_org("Dave's own")
        secret, code = _link(owner, org, dave.email, "admin"), owner.join_code(org)
        assert _look_up(owner.http.app, secret).json()["has_account"] is True
        accepted = dave.accept(secret, code)
        assert (accepted.status_code, accepted.json()["my_role"]) == (201, "admin")
        assert {o["id"] for o in dave.http.get("/api/v1/organizations").json()} == {org, other}

    def test_an_account_does_not_replace_the_id(self, team) -> None:
        org, owner, _, _, dave = team
        secret, code = _link(owner, org, dave.email), owner.join_code(org)
        codes = [dave.accept(secret, _wrong(code)).json()["code"] for _ in range(5)]
        assert codes == ["wrong_organization_code"] * 4 + ["invitation_locked"]
        assert dave.accept(secret, code).json()["code"] == "invitation_locked"
        assert dave.http.get("/api/v1/organizations").json() == []

    def test_the_link_alone_is_not_enough(self, team, sql) -> None:
        org, owner, *_ = team
        app = owner.http.app
        secret, code = _link(owner, org, "erin@example.com"), owner.join_code(org)
        for left in (4, 3, 2, 1):
            refused = _register(app, secret, _wrong(code))
            assert (refused.status_code, refused.json()["code"]) == (422, "wrong_organization_code")
            assert f"{left} tr" in refused.json()["detail"]
        assert _register(app, secret, "something else").json()["code"] == "invitation_locked"
        # Now even the right ID does not help, and the page of the link says why.
        assert _register(app, secret, code).json()["code"] == "invitation_locked"
        assert _look_up(app, secret).json()["code"] == "invitation_locked"
        assert sql("SELECT * FROM users WHERE email = 'erin@example.com'") == []

        # The owner sees it and makes a new link. The locked one stays useless.
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        assert row["state"] == "locked"
        renewed = owner.http.post(f"{_org(org)}/invitations/{row['id']}/new-link").json()["secret"]
        assert _register(app, secret, code).json()["code"] == "invitation_not_found"
        assert _register(app, renewed, code).status_code == 201

    def test_many_wrong_ids_at_the_same_moment(self, team, sql) -> None:
        """Counting must not lose any: otherwise somebody gets more than five tries."""
        org, owner, *_ = team
        secret, code = _link(owner, org, "erin@example.com"), owner.join_code(org)
        with ThreadPoolExecutor(12) as pool:
            codes = list(
                pool.map(
                    lambda _: _register(owner.http.app, secret, _wrong(code)).json()["code"],
                    range(12),
                )
            )
        assert codes.count("wrong_organization_code") == 4
        assert codes.count("invitation_locked") == 8
        assert sql("SELECT failed_attempts FROM invitations")[0]["failed_attempts"] == 5

    def test_the_id_alone_is_not_enough(self, team) -> None:
        org, owner, *_ = team
        for secret in ("x", "A" * 43, hash_secret("x")):
            refused = _register(owner.http.app, secret, owner.join_code(org))
            assert (refused.status_code, refused.json()["code"]) == (404, "invitation_not_found")

    def test_the_id_of_another_organization_is_wrong(self, team) -> None:
        org, owner, _, _, dave = team
        other = dave.create_org("Other")
        secret = _link(owner, org, "erin@example.com")
        refused = _register(owner.http.app, secret, dave.join_code(other))
        assert refused.json()["code"] == "wrong_organization_code"

    def test_a_link_works_once(self, team) -> None:
        org, owner, _, _, dave = team
        app, code = owner.http.app, owner.join_code(org)
        secret = _link(owner, org, "erin@example.com")
        assert _register(app, secret, code).status_code == 201
        assert _register(app, secret, code, name="Mallory").status_code == 404
        assert _look_up(app, secret).status_code == 404
        assert owner.http.get(f"{_org(org)}/invitations").json() == []

    def test_a_link_works_once_even_at_the_same_moment(self, team, sql) -> None:
        org, owner, *_ = team
        code, secret = owner.join_code(org), _link(owner, org, "erin@example.com")
        with ThreadPoolExecutor(5) as pool:
            codes = list(
                pool.map(lambda _: _register(owner.http.app, secret, code).status_code, range(5))
            )
        assert sorted(codes) == [201, 404, 404, 404, 404]
        assert len(sql("SELECT * FROM users WHERE email = 'erin@example.com'")) == 1

    def test_a_link_expires(self, team, sql) -> None:
        org, owner, *_ = team
        code, secret = owner.join_code(org), _link(owner, org, "erin@example.com")
        sql("UPDATE invitations SET expires_at = now() - interval '1 second'")
        for response in (_look_up(owner.http.app, secret), _register(owner.http.app, secret, code)):
            assert (response.status_code, response.json()["code"]) == (409, "invitation_expired")
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        assert row["state"] == "expired"

    def test_the_email_cannot_be_changed(self, team) -> None:
        org, owner, *_ = team
        code, secret = owner.join_code(org), _link(owner, org, "erin@example.com")
        joined = _register(owner.http.app, secret, code, email="mallory@example.com")
        assert joined.json()["user"]["email"] == "erin@example.com"

    def test_a_link_is_only_for_its_own_account(self, team) -> None:
        org, owner, _, member, dave = team
        code, secret = owner.join_code(org), _link(owner, org, "erin@example.com")
        refused = dave.accept(secret, code)
        assert (refused.status_code, refused.json()["code"]) == (403, "wrong_account")
        # Trying with the wrong account does not use up the tries of the right one.
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        assert row["state"] == "open"
        assert _register(owner.http.app, secret, code).status_code == 201

    def test_no_second_account_for_the_same_email(self, team) -> None:
        org, owner, _, _, dave = team
        code, secret = owner.join_code(org), _link(owner, org, dave.email)
        refused = _register(owner.http.app, secret, code, password=NEW_PASSWORD)
        assert (refused.status_code, refused.json()["code"]) == (409, "email_taken")
        # The password of the existing account is untouched, and the link still works.
        login = {"email": dave.email, "password": PASSWORD}
        assert dave.http.post("/api/v1/auth/login", json=login).status_code == 200
        assert dave.accept(secret, code).status_code == 201

    def test_a_canceled_link_does_not_work(self, team) -> None:
        org, owner, *_ = team
        secret = _link(owner, org, "erin@example.com")
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        url = f"{_org(org)}/invitations/{row['id']}"
        assert owner.http.delete(url).status_code == 204
        assert _look_up(owner.http.app, secret).status_code == 404
        assert owner.http.delete(url).status_code == 404

    @pytest.mark.parametrize(
        "body",
        [
            {"password": "short"},
            {"name": "   "},
            {"name": "x" * 101},
            {"name": "Alice\u202egnp"},  # writes backwards
            {"name": "two\nlines"},
            {"organization_code": ""},
        ],
    )
    def test_wrong_input_does_not_use_up_a_try(self, team, sql, body) -> None:
        org, owner, *_ = team
        code, secret = owner.join_code(org), _link(owner, org, "erin@example.com")
        full = {"secret": secret, "organization_code": code, "name": "Erin", "password": PASSWORD}
        http = TestClient(owner.http.app)
        assert http.post("/api/v1/invitations/register", json=full | body).status_code == 422
        assert sql("SELECT failed_attempts FROM invitations")[0]["failed_attempts"] == 0


@pytest.mark.integration
class TestInviting:
    def test_many_at_once_with_mistakes(self, team) -> None:
        org, owner, _, member, _ = team
        typed = [
            "Erin Example <ERIN@example.com>",
            "frank@example.com",
            " frank@example.com ",  # twice
            member.email,
            "not an email",
            "",
        ]
        results = owner.invite(org, *typed).json()
        assert [(r["email"], r["result"]) for r in results] == [
            ("erin@example.com", "invited"),
            ("frank@example.com", "invited"),
            (member.email, "already_member"),
            ("not an email", "not_an_email"),
        ]
        assert [bool(r["secret"]) for r in results] == [True, True, False, False]

    def test_five_hundred(self, team) -> None:
        org, owner, *_ = team
        emails = [f"person{n}@example.com" for n in range(500)]
        results = owner.invite(org, *emails).json()
        assert len({r["secret"] for r in results}) == 500
        assert len(owner.http.get(f"{_org(org)}/invitations").json()) == 500
        assert owner.invite(org, *emails, "one-more@example.com").status_code == 422
        more = [f"other{n}@example.com" for n in range(500)]
        assert owner.invite(org, *more).status_code == 201
        full = owner.invite(org, "one-more@example.com")
        assert (full.status_code, full.json()["code"]) == (409, "too_many_invitations")

    def test_inviting_again_replaces_the_link(self, team) -> None:
        org, owner, *_ = team
        code, app = owner.join_code(org), owner.http.app
        old, new = (_link(owner, org, "erin@example.com") for _ in range(2))
        assert _register(app, old, code).status_code == 404
        assert _register(app, new, code).status_code == 201

    def test_only_the_hash_of_a_link_is_stored(self, team, sql) -> None:
        org, owner, *_ = team
        secret = _link(owner, org, "erin@example.com")
        (row,) = sql("SELECT * FROM invitations")
        assert row["token_hash"] == hash_secret(secret)
        assert secret not in str(dict(row)) + str(sql("SELECT * FROM audit_logs"))
        assert "secret" not in owner.http.get(f"{_org(org)}/invitations").json()[0]

    def test_nobody_is_invited_as_an_owner(self, team, sql) -> None:
        org, owner, *_ = team
        assert owner.invite(org, "erin@example.com", role="owner").status_code == 422
        _link(owner, org, "erin@example.com")
        with pytest.raises(DBAPIError, match="ck_invitations_role"):
            sql("UPDATE invitations SET role = 'owner'")

    def test_admins_invite_only_members(self, team) -> None:
        org, owner, admin, *_ = team
        assert admin.invite(org, "erin@example.com", role="admin").status_code == 403
        assert admin.invite(org, "erin@example.com").status_code == 201

    def test_admins_cannot_take_the_link_of_another_admin(self, team) -> None:
        """Otherwise an admin could make a second admin account, or change who becomes one."""
        org, owner, admin, *_ = team
        secret = _link(owner, org, "erin@example.com", "admin")
        (row,) = admin.http.get(f"{_org(org)}/invitations").json()
        assert row["can_manage"] is False
        url = f"{_org(org)}/invitations/{row['id']}"
        assert admin.http.post(f"{url}/new-link").status_code == 403
        assert admin.http.delete(url).status_code == 403
        (result,) = admin.invite(org, "erin@example.com").json()
        assert (result["result"], result["secret"]) == ("already_invited", None)
        joined = _register(owner.http.app, secret, owner.join_code(org))
        assert joined.status_code == 201
        assert _roles(owner, org)["erin@example.com"] == "admin"

    def test_a_removed_admin_cannot_come_back_with_an_old_link(self, team) -> None:
        org, owner, admin, *_ = team
        code = owner.join_code(org)
        own = _link(admin, org, "second-account@example.com")
        others = _link(owner, org, "erin@example.com")
        assert owner.http.delete(f"{_org(org)}/members/{admin.id}").status_code == 204
        assert _register(owner.http.app, own, code).status_code == 404
        assert _register(owner.http.app, others, code).status_code == 201

    def test_links_end_with_the_right_to_invite(self, team) -> None:
        org, owner, admin, member, _ = team
        code, app = owner.join_code(org), owner.http.app
        members = f"{_org(org)}/members"
        assert owner.http.patch(f"{members}/{member.id}", json={"role": "owner"}).status_code == 200
        for_admin = _link(member, org, "erin@example.com", "admin")
        for_member = _link(member, org, "frank@example.com")
        # From owner to admin: only invitations for members are still allowed.
        assert owner.http.patch(f"{members}/{member.id}", json={"role": "admin"}).status_code == 200
        assert _look_up(app, for_admin).status_code == 404
        assert _look_up(app, for_member).status_code == 200
        # From admin to member: none.
        owner.http.patch(f"{members}/{member.id}", json={"role": "member"})
        assert _register(app, for_member, code).status_code == 404

    def test_other_organizations_stay_hidden(self, team) -> None:
        org, owner, _, _, dave = team
        other = dave.create_org("Other")
        _link(owner, org, "erin@example.com")
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        assert dave.http.get(f"{_org(other)}/invitations").json() == []
        url = f"{_org(other)}/invitations/{row['id']}"
        assert dave.http.post(f"{url}/new-link").status_code == 404
        assert dave.http.delete(url).status_code == 404


# --- Asking to join -------------------------------------------------------------------------------


@pytest.mark.integration
class TestAsking:
    def test_accepted(self, team) -> None:
        org, owner, admin, _, dave = team
        asked = _ask(dave, owner.join_code(org).lower())
        assert (asked.status_code, asked.json()["organization_name"]) == (201, "Acme Corp")
        assert _my_requests(dave) == [("Acme Corp", "waiting")]
        # Until somebody decides, they see nothing at all.
        assert dave.http.get("/api/v1/organizations").json() == []
        for path in ("", "/members", "/documents", "/conversations", "/workflow-runs"):
            assert dave.http.get(f"{_org(org)}{path}").status_code == 404

        (row,) = _waiting(admin, org)
        assert (row["name"], row["email"]) == ("Dave", dave.email)
        assert _decide(admin, org, [row["id"]], True).json() == {"decided": 1}
        assert _roles(owner, org)[dave.email] == "member"
        assert dave.http.get(_org(org)).json()["my_role"] == "member"
        assert _my_requests(dave) == []
        assert _waiting(owner, org) == []

    def test_rejected(self, team, sql) -> None:
        org, owner, _, _, dave = team
        code = owner.join_code(org)
        _ask(dave, code)
        assert _decide(owner, org, [_waiting(owner, org)[0]["id"]], False).status_code == 200
        assert _my_requests(dave) == [("Acme Corp", "rejected")]
        assert dave.http.get(_org(org)).status_code == 404
        assert _ask(dave, code).json()["code"] == "recently_rejected"
        sql("UPDATE join_requests SET decided_at = now() - interval '25 hours'")
        assert _ask(dave, code).status_code == 201
        assert _my_requests(dave) == [("Acme Corp", "waiting")]  # only the newest

    def test_many_at_once(self, team, new_user) -> None:
        org, owner, *_ = team
        people = [new_user(f"person{n}") for n in range(4)]
        for person in people:
            assert _ask(person, owner.join_code(org)).status_code == 201
        rows = _waiting(owner, org)
        assert [r["email"] for r in rows] == [p.email for p in people]  # the longest waiting first
        ids = [r["id"] for r in rows]
        assert _decide(owner, org, ids[:3], True).json() == {"decided": 3}
        # Those that were decided already are left alone.
        assert _decide(owner, org, ids, False).json() == {"decided": 1}
        assert {p.email for p in people[:3]} <= _roles(owner, org).keys()
        assert people[3].email not in _roles(owner, org)

    def test_asking_twice(self, team) -> None:
        org, owner, _, _, dave = team
        assert _ask(dave, owner.join_code(org)).status_code == 201
        assert _ask(dave, owner.join_code(org)).json()["code"] == "already_requested"

    def test_taking_it_back(self, team) -> None:
        org, owner, _, member, dave = team
        request = _ask(dave, owner.join_code(org)).json()["id"]
        url = f"/api/v1/join-requests/{request}"
        assert member.http.delete(url).status_code == 404  # not theirs
        assert dave.http.delete(url).status_code == 204
        assert _waiting(owner, org) == []
        assert dave.http.delete(url).status_code == 404

    def test_a_decided_request_cannot_be_taken_back(self, team) -> None:
        org, owner, _, _, dave = team
        request = _ask(dave, owner.join_code(org)).json()["id"]
        _decide(owner, org, [request], False)
        assert dave.http.delete(f"/api/v1/join-requests/{request}").status_code == 404
        assert _my_requests(dave) == [("Acme Corp", "rejected")]

    def test_wrong_ids_reveal_nothing(self, team) -> None:
        org, owner, _, _, dave = team
        code = owner.join_code(org)
        assert owner.http.patch(f"{_org(org)}/joining", json={"is_open": False}).status_code == 200
        closed = _ask(dave, code)
        unknown = _ask(dave, _wrong(code))
        nonsense = _ask(dave, "?")
        assert closed.status_code == unknown.status_code == nonsense.status_code == 404
        assert closed.json() == unknown.json() == nonsense.json()
        assert closed.json()["code"] == "wrong_organization_code"

    def test_members_and_suspended_people_cannot_ask(self, team, sql) -> None:
        org, owner, _, member, _ = team
        assert _ask(member, owner.join_code(org)).json()["code"] == "already_member"
        sql("UPDATE memberships SET status = 'suspended' WHERE user_id = :id", id=member.id)
        assert _ask(member, owner.join_code(org)).json()["code"] == "membership_suspended"
        assert _waiting(owner, org) == []

    def test_suspended_people_cannot_use_an_invitation(self, team, sql) -> None:
        org, owner, _, member, _ = team
        sql("UPDATE memberships SET status = 'suspended' WHERE user_id = :id", id=member.id)
        (result,) = owner.invite(org, member.email).json()
        assert result["result"] == "already_member"

    def test_only_owners_and_admins_decide(self, team) -> None:
        org, owner, _, member, dave = team
        request = _ask(dave, owner.join_code(org)).json()["id"]
        assert _decide(member, org, [request], True).status_code == 403
        assert _decide(dave, org, [request], True).status_code == 404

    def test_only_the_own_organization_decides(self, team, new_user) -> None:
        org, owner, _, _, dave = team
        mallory = new_user("mallory")
        other = mallory.create_org("Mallory's")
        request = _ask(dave, owner.join_code(org)).json()["id"]
        assert _waiting(mallory, other) == []
        assert _decide(mallory, other, [request], True).json() == {"decided": 0}
        assert dave.http.get("/api/v1/organizations").json() == []

    def test_an_invitation_closes_the_request_and_the_other_way_round(self, team, new_user) -> None:
        org, owner, _, _, dave = team
        code = owner.join_code(org)
        _ask(dave, code)
        assert dave.accept(_link(owner, org, dave.email, "admin"), code).status_code == 201
        assert _waiting(owner, org) == []

        frank = new_user("frank")
        secret = _link(owner, org, frank.email, "admin")
        request = _ask(frank, code).json()["id"]
        _decide(owner, org, [request], True)
        assert _roles(owner, org)[frank.email] == "member"
        assert owner.http.get(f"{_org(org)}/invitations").json() == []
        assert frank.accept(secret, code).status_code == 404


# --- Who sees and changes the organization ID -----------------------------------------------------


@pytest.mark.integration
class TestOrganizationId:
    def test_replacing_it(self, team) -> None:
        org, owner, admin, member, dave = team
        app, old = owner.http.app, owner.join_code(org)
        secret = _link(owner, org, "erin@example.com")
        replaced = owner.http.post(f"{_org(org)}/joining/new-code")
        assert replaced.status_code == 200
        new = replaced.json()["organization_code"]
        assert new != old
        assert admin.join_code(org) == new

        assert _ask(dave, old).status_code == 404
        assert _ask(dave, new).status_code == 201
        # An open invitation needs the new one as well. Members notice nothing.
        assert _register(app, secret, old).json()["code"] == "wrong_organization_code"
        assert _register(app, secret, new).status_code == 201
        assert member.http.get(_org(org)).status_code == 200

    def test_invitations_work_while_asking_is_switched_off(self, team) -> None:
        org, owner, *_ = team
        owner.http.patch(f"{_org(org)}/joining", json={"is_open": False})
        assert owner.http.get(f"{_org(org)}/joining").json()["is_open"] is False
        secret = _link(owner, org, "erin@example.com")
        assert _register(owner.http.app, secret, owner.join_code(org)).status_code == 201

    def test_members_never_see_it(self, team) -> None:
        org, owner, _, member, _ = team
        code = owner.join_code(org)
        assert member.http.get(f"{_org(org)}/joining").status_code == 403
        for path in (_org(org), "/api/v1/organizations", f"{_org(org)}/members"):
            assert code not in member.http.get(path).text

    def test_everything_is_audited(self, team, sql) -> None:
        org, owner, admin, _, dave = team
        start = len(sql("SELECT id FROM audit_logs"))
        _link(owner, org, "erin@example.com")
        (row,) = owner.http.get(f"{_org(org)}/invitations").json()
        owner.http.post(f"{_org(org)}/invitations/{row['id']}/new-link")
        owner.http.delete(f"{_org(org)}/invitations/{row['id']}")
        request = _ask(dave, owner.join_code(org)).json()["id"]
        _decide(admin, org, [request], False)
        owner.http.patch(f"{_org(org)}/joining", json={"is_open": False})
        owner.http.patch(f"{_org(org)}/joining", json={"is_open": False})  # nothing changes
        owner.http.patch(f"{_org(org)}/joining", json={"is_open": True})
        owner.http.post(f"{_org(org)}/joining/new-code")
        rows = sql("SELECT * FROM audit_logs ORDER BY created_at")[start:]
        assert [(r["action"], r["actor_id"]) for r in rows] == [
            ("invitation.created:member", owner.id),
            ("invitation.renewed", owner.id),
            ("invitation.canceled", owner.id),
            ("join_request.created", dave.id),
            ("join_request.rejected", admin.id),
            ("organization.joining_closed", owner.id),
            ("organization.joining_opened", owner.id),
            ("organization.code_replaced", owner.id),
        ]


# --- Directly in the database, as the runtime role ------------------------------------------------


@pytest.mark.integration
class TestDatabase:
    @pytest.fixture
    def rows(self, team):
        """One open invitation and one waiting request in the organization of the team."""
        org, owner, _, _, dave = team
        _link(owner, org, "erin@example.com")
        _ask(dave, owner.join_code(org))
        return UUID(org), owner, dave

    def test_without_a_context_there_is_nothing(self, rows) -> None:
        with get_sessionmaker()() as db:
            for table in ("invitations", "join_requests"):
                assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0

    def test_another_organization_sees_nothing(self, rows) -> None:
        with tenant_session(uuid4(), uuid4()) as db:
            for table in ("invitations", "join_requests"):
                assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
            assert db.execute(text("UPDATE invitations SET role = 'admin'")).rowcount == 0
            assert db.execute(text("UPDATE join_requests SET status = 'accepted'")).rowcount == 0

    def test_people_see_but_cannot_accept_their_own_request(self, rows) -> None:
        _, _, dave = rows
        with get_sessionmaker()() as db:
            set_tenant_context(db, user_id=dave.id, organization_id=None)
            assert db.execute(text("SELECT count(*) FROM join_requests")).scalar_one() == 1
            assert db.execute(text("SELECT count(*) FROM invitations")).scalar_one() == 0
            accept = text("UPDATE join_requests SET status = 'accepted'")
            assert db.execute(accept).rowcount == 0

    def test_a_decision_cannot_be_deleted(self, rows, sql, owner_engine) -> None:
        """Neither with the database alone, nor with our own check alone."""
        _, _, dave = rows
        sql("UPDATE join_requests SET status = 'rejected', decided_at = now()")
        (request,) = sql("SELECT id FROM join_requests")
        with get_sessionmaker()() as db:
            set_tenant_context(db, user_id=dave.id, organization_id=None)
            assert db.execute(text("DELETE FROM join_requests")).rowcount == 0
        with Session(owner_engine) as db, pytest.raises(NotFoundError):
            take_back_request(db, db.get_one(User, dave.id), request["id"])
        assert len(sql("SELECT id FROM join_requests")) == 1

    def test_nobody_can_ask_in_the_name_of_somebody_else(self, rows) -> None:
        org, owner, dave = rows
        insert = text(
            "INSERT INTO join_requests (id, organization_id, user_id, status) "
            "VALUES (gen_random_uuid(), :org, :user, :status)"
        )
        for user, status in ((owner.id, "waiting"), (dave.id, "accepted")):
            with tenant_session(org, dave.id) as db, pytest.raises(DBAPIError, match="row-level"):
                db.execute(insert, {"org": org, "user": user, "status": status})

    def test_the_functions_answer_only_the_application(self, owner_engine) -> None:
        with owner_engine.connect() as conn:
            for signature in (
                "app_find_invitation(text)",
                "app_find_organization(text)",
                "app_my_join_requests()",
            ):
                allowed = conn.execute(
                    text("SELECT has_function_privilege('public', :name, 'execute')"),
                    {"name": signature},
                ).scalar_one()
                assert allowed is False, signature


# --- The account ----------------------------------------------------------------------------------


@pytest.mark.integration
class TestAccount:
    def _change(self, http, current=PASSWORD, new=NEW_PASSWORD):
        body = {"current_password": current, "new_password": new}
        return http.post("/api/v1/auth/password", json=body)

    def _login(self, app, email, password):
        http = TestClient(app)
        body = {"email": email, "password": password}
        return http, http.post("/api/v1/auth/login", json=body)

    def test_changing_the_password(self, new_user) -> None:
        alice = new_user("alice")
        app = alice.http.app
        other_browser, response = self._login(app, alice.email, PASSWORD)
        assert response.status_code == 200

        changed = self._change(alice.http)
        assert changed.status_code == 200
        assert "refresh_token=" in changed.headers["Set-Cookie"]
        assert self._login(app, alice.email, PASSWORD)[1].status_code == 401
        assert self._login(app, alice.email, NEW_PASSWORD)[1].status_code == 200
        # Here the session goes on. Everywhere else it has ended.
        assert alice.http.post("/api/v1/auth/refresh").status_code == 200
        assert other_browser.post("/api/v1/auth/refresh").status_code == 401

    def test_the_old_password_is_needed(self, new_user) -> None:
        alice = new_user("alice")
        refused = self._change(alice.http, current="wrong")
        # Not 401, which would tell the website that the session has expired.
        assert (refused.status_code, refused.json()["code"]) == (403, "wrong_password")
        assert self._change(alice.http, new=PASSWORD).json()["code"] == "same_password"
        assert self._change(alice.http, new="short").status_code == 422
        assert self._login(alice.http.app, alice.email, PASSWORD)[1].status_code == 200

    def test_the_name(self, team) -> None:
        org, owner, _, member, _ = team
        changed = member.http.patch("/api/v1/users/me", json={"name": " Mia Member "})
        assert (changed.status_code, changed.json()["name"]) == (200, "Mia Member")
        people = owner.http.get(f"{_org(org)}/members").json()
        assert {p["email"]: p["name"] for p in people}[member.email] == "Mia Member"
        for name in ("", " ", "x" * 101, "a\u202eb", "a\x00b"):
            assert member.http.patch("/api/v1/users/me", json={"name": name}).status_code == 422
        hindi = "क्षत्रिय र्‍य"  # needs an invisible joiner
        assert member.http.patch("/api/v1/users/me", json={"name": hindi}).status_code == 200

    def test_people_without_a_name(self, new_user, sql) -> None:
        """They registered before there were names."""
        alice = new_user("alice")
        org = alice.create_org("Acme")
        sql("UPDATE users SET name = NULL")
        assert alice.http.get("/api/v1/users/me").json()["name"] is None
        assert alice.http.get(f"{_org(org)}/members").json()[0]["name"] is None


# --- Several things at the same moment ------------------------------------------------------------


@pytest.mark.integration
def test_inviting_and_joining_at_the_same_moment(team, new_user) -> None:
    """Everybody locks the organization first. Otherwise two of them could wait for each other."""
    org, owner, admin, *_ = team
    code = owner.join_code(org)
    emails = [f"person{n}@example.com" for n in range(8)]
    secrets = [r["secret"] for r in owner.invite(org, *emails).json()]
    barrier = threading.Barrier(12)
    codes: list[int] = []

    def join(secret) -> None:
        barrier.wait()
        codes.append(_register(owner.http.app, secret, code).status_code)

    def invite_again() -> None:
        barrier.wait()
        codes.append(admin.invite(org, *emails).status_code)

    threads = [threading.Thread(target=join, args=(secret,)) for secret in secrets]
    threads += [threading.Thread(target=invite_again) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert len(codes) == 12
    # Whoever was slower than the new link gets "not found". Nobody gets a server error.
    assert set(codes) <= {201, 404}
