"""Async database engine and session for the service.

One engine for the process, a session-per-unit-of-work via `session_scope`.
Nothing here creates tables — the schema is owned by the backend's migrations
plus the one tracker-table migration in this repo's migrations/ folder.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionFactory = async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """A session that rolls back on error. Handlers commit explicitly when they
    have something to write, so read-only paths don't commit needlessly."""
    async with SessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
