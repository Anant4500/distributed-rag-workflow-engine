"""Every route of the API, tried by everybody who must not use it.

A new route fails here until somebody has decided who may use it, so none can be forgotten.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ANYBODY, SIGNED_IN, MEMBER, ADMIN, OWNER = "anybody", "signed in", "member", "admin", "owner"
ORG = "/api/v1/organizations/{organization_id}"

# ADMIN includes owners, OWNER does not include admins. Where members may change only their own
# things, it says MEMBER here, and the difference is tested with the feature (such as "members
# delete only their own uploads").
WHO_MAY = {
    "GET /health": ANYBODY,
    "GET /ready": ANYBODY,
    "POST /api/v1/auth/register": ANYBODY,
    "POST /api/v1/auth/login": ANYBODY,
    "POST /api/v1/auth/refresh": ANYBODY,
    "POST /api/v1/auth/logout": ANYBODY,
    "POST /api/v1/auth/password": SIGNED_IN,
    "POST /api/v1/auth/password/forgot": ANYBODY,
    # Whoever has the secret of a link may do these two.
    "POST /api/v1/auth/password/link": ANYBODY,
    "POST /api/v1/auth/password/reset": ANYBODY,
    "POST /api/v1/auth/email/send-link": SIGNED_IN,
    "POST /api/v1/auth/email/confirm": SIGNED_IN,
    "GET /api/v1/users/me": SIGNED_IN,
    "PATCH /api/v1/users/me": SIGNED_IN,
    # Whoever has the secret of a link may do these two.
    "POST /api/v1/invitations/look-up": ANYBODY,
    "POST /api/v1/invitations/register": ANYBODY,
    "POST /api/v1/invitations/accept": SIGNED_IN,
    "GET /api/v1/join-requests": SIGNED_IN,
    "POST /api/v1/join-requests": SIGNED_IN,
    "DELETE /api/v1/join-requests/{request_id}": SIGNED_IN,
    "GET /api/v1/organizations": SIGNED_IN,
    "POST /api/v1/organizations": SIGNED_IN,
    f"GET {ORG}": MEMBER,
    f"PATCH {ORG}": OWNER,
    f"GET {ORG}/members": MEMBER,
    f"GET {ORG}/joining": ADMIN,
    f"PATCH {ORG}/joining": OWNER,
    f"POST {ORG}/joining/new-code": OWNER,
    f"GET {ORG}/invitations": ADMIN,
    f"POST {ORG}/invitations": ADMIN,
    f"POST {ORG}/invitations/{{invitation_id}}/new-link": ADMIN,
    f"POST {ORG}/invitations/{{invitation_id}}/send": ADMIN,
    f"DELETE {ORG}/invitations/{{invitation_id}}": ADMIN,
    f"GET {ORG}/join-requests": ADMIN,
    f"POST {ORG}/join-requests/decide": ADMIN,
    f"PATCH {ORG}/members/{{user_id}}": ADMIN,
    f"DELETE {ORG}/members/{{user_id}}": MEMBER,  # to leave
    f"GET {ORG}/documents": MEMBER,
    f"POST {ORG}/documents": MEMBER,
    f"GET {ORG}/documents/{{document_id}}": MEMBER,
    f"DELETE {ORG}/documents/{{document_id}}": MEMBER,
    f"GET {ORG}/documents/{{document_id}}/status": MEMBER,
    f"POST {ORG}/documents/{{document_id}}/retry": MEMBER,
    f"POST {ORG}/documents/{{document_id}}/download": MEMBER,
    f"PUT {ORG}/documents/{{document_id}}/external-ai": ADMIN,
    f"GET {ORG}/ai-info": MEMBER,
    f"GET {ORG}/conversations": MEMBER,
    f"POST {ORG}/conversations": MEMBER,
    f"PATCH {ORG}/conversations/{{conversation_id}}": MEMBER,
    f"DELETE {ORG}/conversations/{{conversation_id}}": MEMBER,
    f"GET {ORG}/conversations/{{conversation_id}}/messages": MEMBER,
    f"POST {ORG}/conversations/{{conversation_id}}/messages": MEMBER,
    f"POST {ORG}/workflows/summarize/runs": MEMBER,
    f"POST {ORG}/workflows/compare/runs": MEMBER,
    f"POST {ORG}/workflows/report/runs": MEMBER,
    f"GET {ORG}/workflow-runs": MEMBER,
    f"GET {ORG}/workflow-runs/{{run_id}}": MEMBER,
    f"DELETE {ORG}/workflow-runs/{{run_id}}": MEMBER,
    f"GET {ORG}/analytics": ADMIN,
}
IN_ORGANIZATION = [route for route, who in WHO_MAY.items() if who in (MEMBER, ADMIN, OWNER)]


def _send(http, route: str, organization_id):
    """Without a body: who somebody is must be checked before what they send."""
    method, path = route.split(" ")
    names = {"user_id", "document_id", "conversation_id", "run_id", "invitation_id", "request_id"}
    ids = {name: uuid4() for name in names} | {"organization_id": organization_id}
    return http.request(method, path.format(**ids))


def test_this_list_is_complete() -> None:
    schema = create_app().openapi()
    routes = {f"{m.upper()} {path}" for path, methods in schema["paths"].items() for m in methods}
    assert routes == set(WHO_MAY)


@pytest.mark.integration
def test_without_signing_in(tenants) -> None:
    app = tenants.alice.http.app
    for route, who in WHO_MAY.items():
        if who == ANYBODY:
            continue
        for headers in ({}, {"Authorization": "Bearer not-a-token"}):
            response = _send(TestClient(app, headers=headers), route, tenants.org_a)
            assert response.status_code == 401, route


@pytest.mark.integration
def test_from_another_organization(tenants) -> None:
    """Bob is an owner, but not here. He gets the same answer as for one that does not exist."""
    for route in IN_ORGANIZATION:
        response = _send(tenants.bob.http, route, tenants.org_a)
        missing = _send(tenants.bob.http, route, uuid4())
        assert (response.status_code, response.json()["code"]) == (
            404,
            "organization_not_found",
        ), route
        assert response.json() == missing.json(), route


@pytest.mark.integration
def test_after_being_removed(tenants) -> None:
    alice, bob = tenants.alice, tenants.bob
    assert alice.add_member(tenants.org_a, bob.email, "admin").status_code == 201
    url = f"/api/v1/organizations/{tenants.org_a}"
    assert bob.http.get(url).status_code == 200
    assert alice.http.delete(f"{url}/members/{bob.id}").status_code == 204
    for route in IN_ORGANIZATION:
        assert _send(bob.http, route, tenants.org_a).status_code == 404, route


@pytest.mark.integration
def test_members_and_admins(tenants) -> None:
    alice, bob = tenants.alice, tenants.bob
    alice.add_member(tenants.org_a, bob.email, "member")
    codes = {route: _send(bob.http, route, tenants.org_a) for route in IN_ORGANIZATION}
    refused = {route for route, response in codes.items() if response.status_code == 403}
    assert refused == {route for route, who in WHO_MAY.items() if who in (ADMIN, OWNER)}
    # The others really arrived: they only miss a body, or something with this ID.
    for route in set(IN_ORGANIZATION) - refused:
        response = codes[route]
        assert response.status_code in (200, 404, 422), route
        assert response.json() != {
            "detail": "Organization not found.",
            "code": "organization_not_found",
        }, route

    url = f"/api/v1/organizations/{tenants.org_a}/members/{bob.id}"
    assert alice.http.patch(url, json={"role": "admin"}).status_code == 200
    for route in IN_ORGANIZATION:
        refused = _send(bob.http, route, tenants.org_a).status_code == 403
        assert refused is (WHO_MAY[route] == OWNER), route
