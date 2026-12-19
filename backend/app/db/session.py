"""Database engine, sessions and the tenant context that row-level security (RLS) relies on.

How a request is tied to a tenant (see ADR 0005):

1. Code calls `set_tenant_context(session, user_id=..., organization_id=...)`.
2. The values are copied into PostgreSQL settings (`app.current_user_id`,
   `app.current_org_id`) with `set_config(..., is_local => true)`, the function form of
   `SET LOCAL`. They vanish when the transaction ends, so a pooled connection can never carry
   one tenant's identity into the next request that borrows it.
3. RLS policies compare each row with those settings. If they are not set, no tenant rows match:
   forgetting to set the context shows nothing rather than everything.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.core.config import get_settings

_SET_CONTEXT = text(
    "SELECT set_config('app.current_user_id', :user_id, true), "
    "set_config('app.current_org_id', :organization_id, true)"
)


class TenantSession(Session):
    """A session that re-applies its tenant context at the start of every transaction."""


def _context_params(session: Session) -> dict[str, str]:
    # An empty string means "not set"; the SQL helper functions turn it into NULL.
    return {
        "user_id": str(session.info.get("user_id") or ""),
        "organization_id": str(session.info.get("organization_id") or ""),
    }


@event.listens_for(TenantSession, "after_begin")
def _apply_context(
    session: Session, _transaction: SessionTransaction, connection: Connection
) -> None:
    # commit() ends the transaction and clears the settings, so apply them again for the next one.
    connection.execute(_SET_CONTEXT, _context_params(session))


def set_tenant_context(
    session: Session, *, user_id: UUID | None, organization_id: UUID | None
) -> None:
    """Set whose data this session may see.

    Security-critical: pass an `organization_id` only after verifying the user's membership (or
    when creating that organization), never straight from request input.
    """
    session.info["user_id"] = user_id
    session.info["organization_id"] = organization_id
    if session.in_transaction():
        session.execute(_SET_CONTEXT, _context_params(session))


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,  # replace connections the server has closed instead of erroring
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,  # keep emails and password hashes out of error messages and logs
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[TenantSession]:
    return sessionmaker(bind=get_engine(), class_=TenantSession, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards.

    Closing rolls back anything not committed. The session starts with no tenant context.
    """
    with get_sessionmaker()() as session:
        yield session


@contextmanager
def tenant_session(organization_id: UUID, user_id: UUID | None = None) -> Iterator[Session]:
    """Session for background jobs, limited to one organization from the first query.

    Workers have no HTTP request to derive a tenant from, so each job must name it explicitly.
    """
    with get_sessionmaker()() as session:
        set_tenant_context(session, user_id=user_id, organization_id=organization_id)
        yield session
