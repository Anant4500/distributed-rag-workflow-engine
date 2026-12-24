"""Attack tests: Bob (Org B) tries to reach Org A through the API and directly in the database."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import get_settings
from app.db.session import (
    TenantSession,
    get_sessionmaker,
    set_tenant_context,
    tenant_session,
)
from app.models.base import Base

pytestmark = pytest.mark.integration

TENANT_TABLES = ["organizations", "memberships", "audit_logs"]


# --- Through the API ----------------------------------------------------------------------------


def test_outsider_gets_404_everywhere_in_another_organization(tenants) -> None:
    org, alice, bob = tenants.org_a, tenants.alice, tenants.bob
    base = f"/api/v1/organizations/{org}"
    member = f"{base}/members/{alice.id}"
    attempts = [
        bob.http.get(base),
        bob.http.get(f"{base}/members"),
        bob.http.post(f"{base}/invitations", json={"emails": [bob.email], "role": "admin"}),
        bob.http.patch(member, json={"role": "member"}),
        bob.http.delete(member),
    ]
    assert [response.status_code for response in attempts] == [404] * 5
    # The answer is the same as for an organization that does not exist.
    missing = bob.http.get(f"/api/v1/organizations/{uuid4()}")
    assert missing.json() == attempts[0].json()


def test_users_only_list_their_own_organizations(tenants) -> None:
    names = [org["name"] for org in tenants.bob.http.get("/api/v1/organizations").json()]
    assert names == ["Org B"]


def test_owner_cannot_manage_foreign_user_through_own_organization(tenants) -> None:
    # Bob is a real owner of Org B, but Alice is not one of its members.
    url = f"/api/v1/organizations/{tenants.org_b}/members/{tenants.alice.id}"
    assert tenants.bob.http.delete(url).status_code == 404


# --- Directly in the database, as the runtime role ------------------------------------------------


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_no_tenant_context_means_no_rows(tenants, table) -> None:
    with get_sessionmaker()() as db:
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_unfiltered_query_returns_only_the_current_tenant(tenants, table) -> None:
    # A developer forgot the WHERE clause. RLS must still hide Org A.
    column = "id" if table == "organizations" else "organization_id"
    with tenant_session(UUID(tenants.org_b)) as db:
        seen = set(db.execute(text(f"SELECT {column} FROM {table}")).scalars())
    assert seen == {UUID(tenants.org_b)}


def test_cross_tenant_update_and_delete_affect_nothing(tenants, owner_engine) -> None:
    with tenant_session(UUID(tenants.org_b)) as db:
        target = {"org": tenants.org_a}
        for statement in (
            "UPDATE organizations SET name = 'hacked' WHERE id = :org",
            "UPDATE memberships SET role = 'member' WHERE organization_id = :org",
            "DELETE FROM memberships WHERE organization_id = :org",
        ):
            assert db.execute(text(statement), target).rowcount == 0
        db.commit()
    with owner_engine.connect() as conn:  # look past RLS to be sure the data is intact
        row = conn.execute(
            text(
                "SELECT o.name, m.role FROM organizations o "
                "JOIN memberships m ON m.organization_id = o.id WHERE o.id = :org"
            ),
            target,
        ).one()
    assert tuple(row) == ("Org A", "owner")


@pytest.mark.parametrize(
    "statement",
    [
        pytest.param(
            "INSERT INTO memberships (id, organization_id, user_id, role) "
            "VALUES (gen_random_uuid(), :org_a, :bob, 'owner')",
            id="join-another-org",
        ),
        pytest.param(
            "INSERT INTO audit_logs (id, organization_id, action, resource_type) "
            "VALUES (gen_random_uuid(), :org_a, 'fake', 'fake')",
            id="forge-audit-entry",
        ),
        pytest.param(
            "UPDATE memberships SET organization_id = :org_a WHERE user_id = :bob",
            id="move-own-row-to-another-org",
        ),
        pytest.param(
            "INSERT INTO organizations (id, name, slug, color, join_code) "
            "VALUES (gen_random_uuid(), 'x', 'x', 'green', 'x')",
            id="create-org-outside-context",
        ),
    ],
)
def test_cross_tenant_writes_are_refused(tenants, statement) -> None:
    params = {"org_a": tenants.org_a, "bob": tenants.bob.id}
    with (
        tenant_session(UUID(tenants.org_b), tenants.bob.id) as db,
        pytest.raises(DBAPIError, match="row-level security"),
    ):
        db.execute(text(statement), params)


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"]
)
def test_audit_log_is_append_only(tenants, statement) -> None:
    with (
        tenant_session(UUID(tenants.org_b)) as db,
        pytest.raises(DBAPIError, match="permission denied"),
    ):
        db.execute(text(statement))


def test_context_survives_commit_but_never_leaks_through_the_pool(tenants) -> None:
    count = text("SELECT count(*) FROM organizations")
    backend = text("SELECT pg_backend_pid()")
    # A pool of exactly one connection guarantees the second session reuses the first one's.
    engine = create_engine(get_settings().database_url, pool_size=1, max_overflow=0)
    try:
        with TenantSession(bind=engine) as db:
            set_tenant_context(db, user_id=None, organization_id=UUID(tenants.org_b))
            assert db.execute(count).scalar_one() == 1
            db.commit()
            assert db.execute(count).scalar_one() == 1  # re-applied for the new transaction
            pid = db.execute(backend).scalar_one()
        with TenantSession(bind=engine) as db:
            assert db.execute(backend).scalar_one() == pid  # really the same connection
            assert db.execute(count).scalar_one() == 0  # with no trace of the previous tenant
    finally:
        engine.dispose()


def test_every_tenant_table_has_rls(owner_engine) -> None:
    """Guards future milestones: a new table with organization_id but no RLS fails here."""
    expected = {"organizations"} | {
        table.name for table in Base.metadata.tables.values() if "organization_id" in table.columns
    }
    with owner_engine.connect() as conn:
        protected = set(
            conn.execute(
                text(
                    "SELECT relname FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid "
                    "WHERE c.relrowsecurity"
                )
            ).scalars()
        )
    assert expected >= set(TENANT_TABLES)
    assert expected - protected == set()
