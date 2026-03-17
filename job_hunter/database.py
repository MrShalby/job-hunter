"""
database.py
-----------
SQLite database layer for the AI Job Hunting Agent.

Tables:
  - companies       : Tracked company websites
  - jobs            : All scraped job listings
  - matched_jobs    : Jobs that passed the LLM matching threshold

Uses context managers and parameterized queries for safety.
"""

import sqlite3
import logging
from contextlib import contextmanager
from datetime import datetime
from typing import Generator, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Schema DDL
# ---------------------------------------------------------------------------

_SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS companies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    website         TEXT    NOT NULL UNIQUE,
    country         TEXT,
    career_url      TEXT,
    platform        TEXT, -- Greenhouse, Lever, etc.
    last_scanned_at TEXT,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id      INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title           TEXT    NOT NULL,
    location        TEXT,
    description     TEXT,
    apply_link      TEXT    NOT NULL,
    scraped_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE(company_id, apply_link)
);

CREATE TABLE IF NOT EXISTS matched_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    match_score     REAL    NOT NULL,
    match_reason    TEXT,
    scoring_json    TEXT, -- Detailed breakdown
    notified        INTEGER NOT NULL DEFAULT 0,
    matched_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS user_preferences (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    key             TEXT    NOT NULL UNIQUE,
    value           TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS interaction_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    event_type      TEXT    NOT NULL, -- CLICK, IGNORE, SAVE, APPLY
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    status          TEXT    NOT NULL, -- SHORTLISTED, APPLIED, INTERVIEW, OFFER, REJECTED
    notes           TEXT,
    resume_version  TEXT,
    applied_at      TEXT,
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS scraper_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    url             TEXT    NOT NULL,
    status          TEXT    NOT NULL, -- SUCCESS, FAILED
    error_message   TEXT,
    duration_ms     INTEGER,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS skill_gaps (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    skill           TEXT    NOT NULL UNIQUE,
    frequency       INTEGER NOT NULL DEFAULT 1,
    impact_score    REAL    NOT NULL DEFAULT 0.0,
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS analytics_metrics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    metric_name     TEXT    NOT NULL,
    metric_value    REAL    NOT NULL,
    dimension       TEXT, -- e.g. company, category
    recorded_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
"""


# ---------------------------------------------------------------------------
# Database Manager
# ---------------------------------------------------------------------------

class Database:
    """Thread-safe SQLite database wrapper."""

    def __init__(self, db_path: str = "job_hunter.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        """Initialize the database schema."""
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
        logger.info("Database initialized at '%s'", self.db_path)

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        """Yield a connection that auto-commits or rolls back."""
        conn = sqlite3.connect(self.db_path, detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Company helpers
    # ------------------------------------------------------------------

    def upsert_company(self, name: str, website: str, country: str) -> int:
        """Insert a company or ignore if the website already exists. Returns row id."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO companies (name, website, country)
                VALUES (?, ?, ?)
                ON CONFLICT(website) DO NOTHING
                """,
                (name, website, country),
            )
            row = conn.execute(
                "SELECT id FROM companies WHERE website = ?", (website,)
            ).fetchone()
            return row["id"] if row else -1

    def mark_notified(self, job_ids: list[int]) -> None:
        """Mark a list of Job IDs as notified in matched_jobs."""
        if not job_ids:
            return
        with self._connect() as conn:
            conn.executemany(
                "UPDATE matched_jobs SET notified = 1 WHERE job_id = ?",
                [(jid,) for jid in job_ids],
            )

    def update_career_url(self, company_id: int, career_url: str) -> None:
        """Persist the detected career page URL and scan timestamp."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE companies
                SET career_url = ?, last_scanned_at = ?
                WHERE id = ?
                """,
                (career_url, datetime.utcnow().isoformat(), company_id),
            )

    def get_companies_by_country(self, country: str) -> list[sqlite3.Row]:
        """Return all companies matching the given country."""
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM companies WHERE LOWER(country) = LOWER(?)",
                (country,),
            ).fetchall()

    # ------------------------------------------------------------------
    # Job helpers
    # ------------------------------------------------------------------

    def insert_job(
        self,
        company_id: int,
        title: str,
        location: str,
        description: str,
        apply_link: str,
    ) -> Optional[int]:
        """
        Insert a job. Returns the new row id, or None if already exists
        (deduplication by company_id + apply_link).
        """
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO jobs (company_id, title, location, description, apply_link)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (company_id, title, location, description, apply_link),
                )
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                # Duplicate — already seen this job
                return None

    def get_unmatched_jobs(self, company_id: int) -> list[sqlite3.Row]:
        """Return jobs for a company that have not yet been run through the matcher."""
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT j.* FROM jobs j
                LEFT JOIN matched_jobs mj ON mj.job_id = j.id
                WHERE j.company_id = ? AND mj.id IS NULL
                """,
                (company_id,),
            ).fetchall()

    # ------------------------------------------------------------------
    # Matched job helpers
    # ------------------------------------------------------------------

    def insert_matched_job(
        self, job_id: int, score: float, reason: str, scoring_json: str = None
    ) -> Optional[int]:
        """Persist a matched job. Returns row id or None if duplicate."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO matched_jobs (job_id, match_score, match_reason, scoring_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (job_id, score, reason, scoring_json),
                )
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None

    # ------------------------------------------------------------------
    # User Preferences & Interactions
    # ------------------------------------------------------------------

    def set_preference(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, datetime.utcnow().isoformat()),
            )

    def get_preference(self, key: str, default: str = None) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM user_preferences WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def log_interaction(self, job_id: int, event_type: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO interaction_history (job_id, event_type) VALUES (?, ?)",
                (job_id, event_type),
            )

    # ------------------------------------------------------------------
    # Application Tracking
    # ------------------------------------------------------------------

    def update_application_status(
        self, job_id: int, status: str, notes: str = None, resume_version: str = None, applied_at: str = None
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO applications (job_id, status, notes, resume_version, applied_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET 
                    status=excluded.status, 
                    notes=COALESCE(excluded.notes, applications.notes),
                    resume_version=COALESCE(excluded.resume_version, applications.resume_version),
                    applied_at=COALESCE(excluded.applied_at, applications.applied_at),
                    updated_at=excluded.updated_at
                """,
                (job_id, status, notes, resume_version, applied_at, datetime.utcnow().isoformat()),
            )

    # ------------------------------------------------------------------
    # Analytics & Monitoring
    # ------------------------------------------------------------------

    def log_scrape(self, url: str, status: str, error_message: str = None, duration_ms: int = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO scraper_logs (url, status, error_message, duration_ms) VALUES (?, ?, ?, ?)",
                (url, status, error_message, duration_ms),
            )

    def update_skill_gap(self, skill: str, impact_score: float = 0.0) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO skill_gaps (skill, frequency, impact_score, updated_at)
                VALUES (?, 1, ?, ?)
                ON CONFLICT(skill) DO UPDATE SET 
                    frequency = frequency + 1,
                    impact_score = MAX(impact_score, excluded.impact_score),
                    updated_at = excluded.updated_at
                """,
                (skill, impact_score, datetime.utcnow().isoformat()),
            )

    def record_metric(self, name: str, value: float, dimension: str = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analytics_metrics (metric_name, metric_value, dimension) VALUES (?, ?, ?)",
                (name, value, dimension),
            )

    # ------------------------------------------------------------------
    # Stats update
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        """Return basic statistics for logging / monitoring."""
        with self._connect() as conn:
            return {
                "companies": conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
                "jobs": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                "matched_jobs": conn.execute("SELECT COUNT(*) FROM matched_jobs").fetchone()[0],
                "applied_jobs": conn.execute("SELECT COUNT(*) FROM applications WHERE status='APPLIED'").fetchone()[0],
                "failed_scrapes": conn.execute("SELECT COUNT(*) FROM scraper_logs WHERE status='FAILED'").fetchone()[0],
                "skill_gaps": conn.execute("SELECT COUNT(*) FROM skill_gaps").fetchone()[0],
                "notified": conn.execute(
                    "SELECT COUNT(*) FROM matched_jobs WHERE notified=1"
                ).fetchone()[0],
            }
