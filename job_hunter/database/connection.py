"""
job_hunter.database.connection
-------------------------------
Async PostgreSQL connection pool and session management.

Uses ``asyncpg`` as the underlying driver with SQLAlchemy 2.0's
async engine/session API.  Provides:

- ``async_engine``       — shared async engine (connection-pool managed)
- ``AsyncSessionLocal``  — async session factory
- ``get_db()``           — FastAPI dependency injection helper
- ``init_db()``          — create all tables from ORM metadata
- ``close_db()``         — graceful engine shutdown
"""

from __future__ import annotations

import logging
import os
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_hunter.database.models import Base

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://jobhunter:password@localhost:5432/jobhunter",
)

# ---------------------------------------------------------------------------
# Engine & Session Factory
# ---------------------------------------------------------------------------

async_engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=3600,
    connect_args={
        "server_settings": {
            "application_name": "job_hunter",
        },
    },
)

AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ---------------------------------------------------------------------------
# FastAPI Dependency
# ---------------------------------------------------------------------------

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Yield an async database session for use as a FastAPI dependency.

    Usage::

        @app.get("/items")
        async def list_items(db: AsyncSession = Depends(get_db)):
            result = await db.execute(select(Item))
            return result.scalars().all()

    The session is automatically closed when the request completes
    (even if an exception is raised).
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ---------------------------------------------------------------------------
# Lifecycle Helpers
# ---------------------------------------------------------------------------

async def init_db() -> None:
    """
    Create all tables defined in the ORM metadata.

    This is useful during development and initial deployment. In
    production, prefer running the SQL migration files under
    ``migrations/`` for deterministic schema management.

    Raises:
        sqlalchemy.exc.OperationalError: If the database is unreachable.
    """
    try:
        async with async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created successfully.")
    except Exception as exc:
        logger.critical("Failed to initialize database: %s", exc)
        raise


async def close_db() -> None:
    """
    Dispose of the async engine connection pool.

    Call this during application shutdown to release all connections
    cleanly (e.g. in a FastAPI ``on_event('shutdown')`` handler).
    """
    try:
        await async_engine.dispose()
        logger.info("Database connection pool closed.")
    except Exception as exc:
        logger.error("Error closing database connection pool: %s", exc)
        raise
