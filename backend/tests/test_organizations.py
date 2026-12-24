"""Membership rules inside one organization."""

import threading

import pytest
from sqlalchemy import text

from app.models import Color, Role

pytestmark = pytest.mark.integration


def _url(org_id: str, user=None) -> str:
    base = f"/api/v1/organizations/{org_id}/members"
    return f"{base}/{user.id}" if user else base


@pytest.fixture
def team(new_user):
    """One organization with an owner, an admin, a plain member, and an unrelated user."""
    owner, admin, member, outsider = (new_user(n) for n in ("owner", "admin", "member", "outsider"))
    org = owner.create_org("Acme, Inc.")
    assert owner.add_member(org, admin.email, "admin").status_code == 201
    assert owner.add_member(org, member.email).status_code == 201
    return org, owner, admin, member, outsider


def test_creator_becomes_owner(new_user) -> None:
    alice = new_user("alice")
    org = alice.create_org("Acme, Inc.")
    body = alice.http.get(f"/api/v1/organizations/{org}").json()
    assert body["my_role"] == "owner"
    assert body["slug"].startswith("acme-inc-")


def test_new_organizations_get_a_color_that_their_owner_sees_least(new_user) -> None:
    alice, bob = new_user("alice"), new_user("bob")
    of_bob = bob.create_org("Bob's")
    assert bob.http.get(f"/api/v1/organizations/{of_bob}").json()["color"] == "green"
    # Colors of others do not matter, but those of organizations that somebody has joined do.
    assert bob.add_member(of_bob, alice.email).status_code == 201
    for number in range(8):
        alice.create_org(f"Acme {number}")
    colors = [org["color"] for org in alice.http.get("/api/v1/organizations").json()]
    assert colors[:3] == ["blue", "berry", "ochre"]  # in the order of the names
    assert colors[7:] == ["green", "green"]  # there are only eight, so they start again
    assert set(colors) == set(Color)


def test_only_owners_change_the_color(team, owner_engine) -> None:
    org, owner, admin, member, outsider = team
    url = f"/api/v1/organizations/{org}"
    before = member.http.get(url).json()["color"]
    refused = [person.http.patch(url, json={"color": "teal"}) for person in (admin, member)]
    assert [response.status_code for response in refused] == [403, 403]
    assert outsider.http.patch(url, json={"color": "teal"}).status_code == 404  # as if unknown
    assert owner.http.patch(url, json={"color": "#ff0000"}).status_code == 422
    assert member.http.get(url).json()["color"] == before != "teal"

    for _ in range(2):  # the second time, nothing changes
        response = owner.http.patch(url, json={"color": "teal"})
        assert response.status_code == 200
        assert response.json()["color"] == "teal"
    assert member.http.get(url).json()["color"] == "teal"
    query = "SELECT actor_id FROM audit_logs WHERE action = 'organization.color_changed'"
    with owner_engine.connect() as connection:
        assert [str(actor) for actor in connection.scalars(text(query))] == [str(owner.id)]


def test_member_cannot_perform_admin_actions(team) -> None:
    org, _owner, admin, member, outsider = team
    assert member.add_member(org, outsider.email).status_code == 403
    assert member.http.patch(_url(org, member), json={"role": "owner"}).status_code == 403
    assert member.http.delete(_url(org, admin)).status_code == 403
    assert member.http.get(_url(org)).status_code == 200  # but may see who is in the team


def test_admin_cannot_touch_or_create_admins_and_owners(team) -> None:
    org, owner, admin, member, outsider = team
    assert admin.http.patch(_url(org, member), json={"role": "admin"}).status_code == 403
    assert admin.http.patch(_url(org, admin), json={"role": "owner"}).status_code == 403
    assert admin.http.patch(_url(org, owner), json={"role": "member"}).status_code == 403
    assert admin.http.delete(_url(org, owner)).status_code == 403
    assert admin.add_member(org, outsider.email, "admin").status_code == 403
    assert admin.add_member(org, outsider.email, "member").status_code == 201


def _codes(who, org: str, *people) -> list[int]:
    """What somebody gets who tries to remove each of these people."""
    return [who.http.delete(_url(org, person)).status_code for person in people]


def test_an_editor_manages_no_people(team, new_user) -> None:
    """One step above a member, but only for documents."""
    org, owner, admin, member, outsider = team
    editor = new_user("editor")
    assert owner.add_member(org, editor.email, "editor").status_code == 201
    assert _codes(editor, org, member, admin, owner) == [403, 403, 403]
    for person, role in ((editor, "admin"), (editor, "owner"), (member, "editor")):
        assert editor.http.patch(_url(org, person), json={"role": role}).status_code == 403
    assert editor.invite(org, outsider.email).status_code == 403
    url = f"/api/v1/organizations/{org}"
    for path in ("joining", "invitations", "join-requests", "analytics"):
        assert editor.http.get(f"{url}/{path}").status_code == 403, path
    assert editor.http.patch(url, json={"color": "teal"}).status_code == 403
    assert _codes(editor, org, editor) == [204]  # but may leave


def test_only_owners_decide_who_is_an_editor(team, new_user) -> None:
    org, owner, admin, member, outsider = team
    editor = new_user("editor")
    assert owner.add_member(org, editor.email, "editor").status_code == 201
    # Admins let people in, but cannot give them more, or take away what an owner has given.
    assert admin.http.patch(_url(org, member), json={"role": "editor"}).status_code == 403
    assert admin.http.patch(_url(org, editor), json={"role": "member"}).status_code == 403
    assert admin.invite(org, outsider.email, role="editor").status_code == 403
    # An owner invites somebody as an editor. An admin can neither take the link nor change it.
    assert owner.invite(org, outsider.email, role="editor").status_code == 201
    assert admin.invite(org, outsider.email).json()[0]["result"] == "already_invited"
    (invitation,) = admin.http.get(f"/api/v1/organizations/{org}/invitations").json()
    assert (invitation["role"], invitation["can_manage"]) == ("editor", False)
    url = f"/api/v1/organizations/{org}/invitations/{invitation['id']}"
    assert admin.http.post(f"{url}/new-link").status_code == 403
    assert admin.http.delete(url).status_code == 403
    # But admins manage who is in the organization at all.
    assert _codes(admin, org, editor) == [204]


def test_an_admin_who_becomes_an_editor_loses_their_invitations(team) -> None:
    """Otherwise they could let people in with links that they have made before."""
    org, owner, admin, _member, outsider = team
    assert admin.invite(org, outsider.email).status_code == 201
    assert owner.http.patch(_url(org, admin), json={"role": "editor"}).status_code == 200
    assert owner.http.get(f"/api/v1/organizations/{org}/invitations").json() == []


def test_people_who_ask_to_join_are_members(team, new_user) -> None:
    org, owner, _admin, _member, outsider = team
    code = {"organization_code": owner.join_code(org)}
    request = outsider.http.post("/api/v1/join-requests", json=code).json()["id"]
    url = f"/api/v1/organizations/{org}/join-requests/decide"
    owner.http.post(url, json={"request_ids": [request], "accept": True})
    (mine,) = outsider.http.get("/api/v1/organizations").json()
    assert mine["my_role"] == "member"


def test_roles_are_steps() -> None:
    assert [role.value for role in sorted(Role, key=lambda role: role.rank)] == [
        "member",
        "editor",
        "admin",
        "owner",
    ]


def test_owner_can_change_roles_and_remove_members(team) -> None:
    org, owner, admin, member, _ = team
    assert owner.http.patch(_url(org, member), json={"role": "admin"}).json()["role"] == "admin"
    assert owner.http.delete(_url(org, admin)).status_code == 204


def test_removed_member_loses_access_on_the_next_request(team) -> None:
    org, owner, _, member, _ = team
    assert member.http.get(_url(org)).status_code == 200
    assert owner.http.delete(_url(org, member)).status_code == 204
    assert member.http.get(_url(org)).status_code == 404  # same, still unexpired, access token


def test_suspended_member_has_no_access(team, owner_engine) -> None:
    org, _, _, member, _ = team
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE memberships SET status = 'suspended' WHERE user_id = :u"),
            {"u": member.id},
        )
    assert member.http.get(f"/api/v1/organizations/{org}").status_code == 404
    assert member.http.get("/api/v1/organizations").json() == []


def test_last_owner_cannot_leave_or_step_down(team) -> None:
    org, owner, *_ = team
    assert owner.http.delete(_url(org, owner)).json()["code"] == "last_owner"
    response = owner.http.patch(_url(org, owner), json={"role": "member"})
    assert response.json()["code"] == "last_owner"


def test_two_owners_leaving_at_once_still_leaves_one(team, owner_engine) -> None:
    org, owner, admin, *_ = team
    owner.http.patch(_url(org, admin), json={"role": "owner"})
    barrier = threading.Barrier(2)
    results: list[int] = []

    def leave(user) -> None:
        barrier.wait()
        results.append(user.http.delete(_url(org, user)).status_code)

    threads = [threading.Thread(target=leave, args=(user,)) for user in (owner, admin)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert sorted(results) == [204, 409]
    with owner_engine.connect() as conn:
        query = text("SELECT count(*) FROM memberships WHERE role = 'owner'")
        assert conn.execute(query).scalar_one() == 1


def test_member_may_leave(team) -> None:
    org, _, _, member, _ = team
    assert member.http.delete(_url(org, member)).status_code == 204


def test_nobody_is_added_without_agreeing(team) -> None:
    org, owner, _, _, outsider = team
    assert owner.http.post(_url(org), json={"email": outsider.email}).status_code == 405
    assert owner.invite(org, outsider.email).status_code == 201
    assert outsider.http.get("/api/v1/organizations").json() == []


def test_membership_changes_are_audited(team, owner_engine) -> None:
    org, owner, admin, member, _ = team
    owner.http.delete(_url(org, member))
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT action, actor_id FROM audit_logs ORDER BY created_at")
        ).all()
    assert [(row.action, row.actor_id) for row in rows] == [
        ("organization.created", owner.id),
        ("invitation.created:admin", owner.id),
        ("invitation.accepted:admin", admin.id),
        ("invitation.created:member", owner.id),
        ("invitation.accepted:member", member.id),
        ("member.removed", owner.id),
    ]
