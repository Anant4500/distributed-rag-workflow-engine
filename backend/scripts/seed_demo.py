"""Create two demo organizations for local development, so tenant isolation can be seen by hand.

    alice@example.com  owner of "Acme Corp"
    bob@example.com    owner of "Globex"
    carol@example.com  admin of "Acme Corp" and plain member of "Globex"

Safe to run repeatedly: existing users and organizations are left alone.
Usage (from backend/):  uv run python scripts/seed_demo.py
"""

import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.errors import ConflictError  # noqa: E402
from app.db.session import get_sessionmaker, set_tenant_context  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security.dependencies import OrgContext  # noqa: E402
from app.services.auth import register_user  # noqa: E402
from app.services.organizations import (  # noqa: E402
    admit,
    create_organization,
    list_organizations,
)

# Public, fake credentials for local development only. The script refuses to run in production.
DEMO_PASSWORD = "demo-password-123"  # noqa: S105
DEMO_ORGS = {
    "Acme Corp": ("alice@example.com", {"carol@example.com": Role.ADMIN}),
    "Globex": ("bob@example.com", {"carol@example.com": Role.MEMBER}),
}


def main() -> None:
    if get_settings().environment == "production":
        raise SystemExit("Refusing to create demo accounts in production.")

    with get_sessionmaker()() as db:
        emails = {owner for owner, _ in DEMO_ORGS.values()}
        emails |= {email for _, members in DEMO_ORGS.values() for email in members}
        for email in sorted(emails):
            if db.scalar(select(User.id).where(User.email == email)) is None:
                person = register_user(db, email.split("@")[0].title(), email, DEMO_PASSWORD)
                person.email_confirmed_at = datetime.now(UTC)  # these mailboxes do not exist
                db.commit()
                print(f"created user {email}")

        for name, (owner_email, members) in DEMO_ORGS.items():
            owner_id = db.scalars(select(User.id).where(User.email == owner_email)).one()
            set_tenant_context(db, user_id=owner_id, organization_id=None)
            owned = {org.name: org for org, _ in list_organizations(db, owner_id)}
            if name not in owned:
                owned[name], _ = create_organization(db, owner_id, name)
                print(f"created organization {name}")
            context = OrgContext(owned[name].id, owner_id, Role.OWNER)
            set_tenant_context(db, user_id=owner_id, organization_id=context.organization_id)
            for email, role in members.items():
                try:
                    person = db.scalars(select(User).where(User.email == email)).one()
                    admit(db, context, person, role)
                    db.commit()
                    print(f"added {email} to {name} as {role}")
                except ConflictError:
                    pass  # already a member
    print("demo data ready; the shared password is DEMO_PASSWORD in scripts/seed_demo.py")


if __name__ == "__main__":
    main()
