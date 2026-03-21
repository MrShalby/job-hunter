"""
job_hunter.database.models
--------------------------
Async SQLAlchemy ORM models for the AI Job Hunting Agent.

Tables:
    - users           : Registered users
    - user_profiles   : Extended profile data (skills, preferences)
    - companies       : Tracked employer companies
    - jobs            : Scraped job postings
    - job_matches     : AI-scored user↔job matches
    - applications    : Job application tracking
    - agent_runs      : Pipeline execution audit log

All models use the SQLAlchemy 2.0 ``Mapped`` / ``mapped_column`` style
and are compatible with ``asyncpg`` via ``create_async_engine``.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any, List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Declarative Base
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""

    pass


# ---------------------------------------------------------------------------
# Users & Profiles
# ---------------------------------------------------------------------------

class User(Base):
    """
    A registered user of the job-hunting platform.

    Attributes:
        id:              Auto-incrementing primary key.
        email:           Unique email address (login identifier).
        github_username: Optional GitHub handle for profile enrichment.
        created_at:      Row creation timestamp (server-side default).
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    github_username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Relationships ---
    profile: Mapped[Optional["UserProfile"]] = relationship(
        "UserProfile", back_populates="user", uselist=False, lazy="selectin"
    )
    job_matches: Mapped[List["JobMatch"]] = relationship(
        "JobMatch", back_populates="user", lazy="selectin"
    )
    applications: Mapped[List["Application"]] = relationship(
        "Application", back_populates="user", lazy="selectin"
    )
    agent_runs: Mapped[List["AgentRun"]] = relationship(
        "AgentRun", back_populates="user", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}')>"


class UserProfile(Base):
    """
    Extended profile for a user — resume data, skills, and preferences.

    JSONB columns (``skills``, ``preferred_roles``, ``locations``) store
    flexible, schema-less data that can be queried with PostgreSQL JSONB
    operators.

    Attributes:
        id:               Auto-incrementing primary key.
        user_id:          FK → users.id.
        resume_text:      Full-text resume content (for RAG / embeddings).
        skills:           JSONB — e.g. {"technical": [...], "soft": [...]}.
        experience_years: Total years of professional experience.
        preferred_roles:  JSONB — list of target job titles.
        locations:        JSONB — list of preferred work locations.
        salary_min:       Minimum acceptable salary (annual, USD).
        salary_max:       Maximum expected salary (annual, USD).
        updated_at:       Last profile update timestamp.
    """

    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    resume_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    skills: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    experience_years: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    preferred_roles: Mapped[Optional[list[Any]]] = mapped_column(JSONB, nullable=True)
    locations: Mapped[Optional[list[Any]]] = mapped_column(JSONB, nullable=True)
    salary_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # --- Relationships ---
    user: Mapped["User"] = relationship("User", back_populates="profile")

    # --- Indexes ---
    __table_args__ = (
        Index("idx_user_profiles_user_id", "user_id"),
        Index("idx_user_profiles_skills_gin", "skills", postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<UserProfile(id={self.id}, user_id={self.user_id})>"


# ---------------------------------------------------------------------------
# Companies & Jobs
# ---------------------------------------------------------------------------

class Company(Base):
    """
    An employer company whose career pages are scraped for job postings.

    Attributes:
        id:           Auto-incrementing primary key.
        name:         Display name of the company.
        website:      Company home page URL.
        careers_url:  Direct link to the company's careers / jobs page.
        industry:     Optional industry classification.
        last_scraped: Timestamp of the most recent scrape run.
    """

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    website: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    careers_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_scraped: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Relationships ---
    jobs: Mapped[List["Job"]] = relationship(
        "Job", back_populates="company", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Company(id={self.id}, name='{self.name}')>"


class Job(Base):
    """
    A single job posting scraped from a company career page or job board.

    Attributes:
        id:           Auto-incrementing primary key.
        company_id:   FK → companies.id.
        title:        Job title (e.g. "Senior Backend Engineer").
        description:  Full job description text (for RAG / matching).
        location:     Work location or "Remote".
        salary_min:   Minimum posted salary (annual, USD).
        salary_max:   Maximum posted salary (annual, USD).
        posted_date:  Date the job was originally posted.
        source:       Origin platform — "linkedin", "indeed", "remoteok", etc.
        url:          Unique canonical URL to the job posting.
        requirements: JSONB — structured list of required qualifications.
        created_at:   Row creation timestamp.
    """

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    salary_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    posted_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False)
    requirements: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Relationships ---
    company: Mapped["Company"] = relationship("Company", back_populates="jobs")
    matches: Mapped[List["JobMatch"]] = relationship(
        "JobMatch", back_populates="job", lazy="selectin"
    )
    applications: Mapped[List["Application"]] = relationship(
        "Application", back_populates="job", lazy="selectin"
    )

    # --- Indexes ---
    __table_args__ = (
        Index("idx_jobs_company", "company_id"),
        Index("idx_jobs_posted_date", posted_date.desc()),
        Index("idx_jobs_source", "source"),
        Index("idx_jobs_requirements_gin", "requirements", postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<Job(id={self.id}, title='{self.title}', company_id={self.company_id})>"


# ---------------------------------------------------------------------------
# Job Matching
# ---------------------------------------------------------------------------

class JobMatch(Base):
    """
    An AI-scored match between a user and a job posting.

    The multi-dimensional scores are produced by the MatchingAgent and
    stored as DECIMAL(4,2) values on a 0–10 scale.

    Attributes:
        id:                 Auto-incrementing primary key.
        user_id:            FK → users.id.
        job_id:             FK → jobs.id.
        match_score:        Overall composite match score (0–10).
        skill_match:        Technical-skills alignment score.
        experience_fit:     Experience-level fit score.
        compensation_score: Salary-expectations alignment score.
        reasoning:          LLM-generated explanation of the score.
        notified:           Whether the user has been alerted.
        created_at:         Row creation timestamp.
    """

    __tablename__ = "job_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    match_score: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    skill_match: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 2), nullable=True)
    experience_fit: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 2), nullable=True)
    compensation_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(4, 2), nullable=True
    )
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Relationships ---
    user: Mapped["User"] = relationship("User", back_populates="job_matches")
    job: Mapped["Job"] = relationship("Job", back_populates="matches")

    # --- Constraints & Indexes ---
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_user_job"),
        Index("idx_matches_score", match_score.desc()),
        Index("idx_matches_user_id", "user_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<JobMatch(id={self.id}, user_id={self.user_id}, "
            f"job_id={self.job_id}, score={self.match_score})>"
        )


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------

class Application(Base):
    """
    Tracks a job application submitted by or on behalf of a user.

    Attributes:
        id:              Auto-incrementing primary key.
        user_id:         FK → users.id.
        job_id:          FK → jobs.id.
        status:          Current status — "pending", "applied", "interview",
                         "rejected", "offer", etc.
        applied_date:    Date the application was submitted.
        resume_version:  Text/path of the tailored resume used.
        cover_letter:    Generated cover letter text.
        notes:           Free-form notes or AI-generated follow-up tips.
        last_updated:    Timestamp of last status change.
    """

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    applied_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    resume_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cover_letter: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # --- Relationships ---
    user: Mapped["User"] = relationship("User", back_populates="applications")
    job: Mapped["Job"] = relationship("Job", back_populates="applications")

    # --- Indexes ---
    __table_args__ = (
        Index("idx_applications_user_id", "user_id"),
        Index("idx_applications_status", "status"),
    )

    def __repr__(self) -> str:
        return (
            f"<Application(id={self.id}, user_id={self.user_id}, "
            f"job_id={self.job_id}, status='{self.status}')>"
        )


# ---------------------------------------------------------------------------
# Agent Runs (Audit Log)
# ---------------------------------------------------------------------------

class AgentRun(Base):
    """
    Immutable audit record of a single orchestrator pipeline execution.

    Attributes:
        id:               Auto-incrementing primary key.
        run_id:           Unique identifier (UUID4 string) for the run.
        user_id:          FK → users.id.
        agents_executed:  JSONB — list of agent names and their statuses.
        jobs_found:       Total new jobs discovered in this run.
        jobs_matched:     Number of jobs that exceeded the match threshold.
        status:           Overall run status — "running", "completed", "failed".
        started_at:       Pipeline start timestamp.
        completed_at:     Pipeline completion timestamp (NULL while running).
    """

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    agents_executed: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True
    )
    jobs_found: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    jobs_matched: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Relationships ---
    user: Mapped["User"] = relationship("User", back_populates="agent_runs")

    # --- Indexes ---
    __table_args__ = (
        Index("idx_agent_runs_user_id", "user_id"),
        Index("idx_agent_runs_status", "status"),
    )

    def __repr__(self) -> str:
        return (
            f"<AgentRun(id={self.id}, run_id='{self.run_id}', "
            f"status='{self.status}')>"
        )
