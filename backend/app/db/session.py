"""Database engine and sessions (runtime role `app_user`).

The engine holds a pool of open connections that requests borrow and return. It is created lazily
on first use, so importing this module never opens a connection (tests and tools can import it
safely).

From Week 2 every request will set the tenant for RLS with `SET LOCAL app.current_org_id` inside
its transaction. `SET LOCAL` disappears when the transaction ends, so a pooled connection can
never leak one tenant's setting into the next request that borrows it.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,  # replace connections the server has closed instead of erroring
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 5},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
