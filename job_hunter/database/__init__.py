"""
job_hunter.database
-------------------
Async PostgreSQL database layer for the AI Job Hunting Agent.

Exports all ORM models, the async engine, session factory,
and the FastAPI dependency injection helper.
"""

from job_hunter.database.models import (
    Base,
    User,
    UserProfile,
    Company,
    Job,
    JobMatch,
    Application,
    AgentRun,
)
from job_hunter.database.connection import (
    async_engine,
    AsyncSessionLocal,
    get_db,
    init_db,
    close_db,
)

__all__ = [
    # ORM
    "Base",
    "User",
    "UserProfile",
    "Company",
    "Job",
    "JobMatch",
    "Application",
    "AgentRun",
    # Connection
    "async_engine",
    "AsyncSessionLocal",
    "get_db",
    "init_db",
    "close_db",
]
