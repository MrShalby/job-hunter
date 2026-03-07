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
    notified        INTEGER NOT NULL DEFAULT 0,
    matched_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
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
        self, job_id: int, score: float, reason: str
    ) -> Optional[int]:
        """Persist a matched job. Returns row id or None if duplicate."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO matched_jobs (job_id, match_score, match_reason)
                    VALUES (?, ?, ?)
                    """,
                    (job_id, score, reason),
                )
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None

    def get_unnotified_matched_jobs(self) -> list[sqlite3.Row]:
        """
        Return matched jobs that haven't been sent via Telegram yet.
        Joins with jobs and companies tables for a complete payload.
        """
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT
                    mj.id        AS matched_id,
                    mj.match_score,
                    mj.match_reason,
                    j.id         AS job_id,
                    j.title,
                    j.location,
                    j.apply_link,
                    c.name       AS company_name
                FROM matched_jobs mj
                JOIN jobs      j ON j.id = mj.job_id
                JOIN companies c ON c.id = j.company_id
                WHERE mj.notified = 0
                ORDER BY mj.match_score DESC
                """
            ).fetchall()

    def mark_notified(self, matched_job_ids: list[int]) -> None:
        """Mark a list of matched job IDs as notified."""
        if not matched_job_ids:
            return
        with self._connect() as conn:
            conn.executemany(
                "UPDATE matched_jobs SET notified = 1 WHERE id = ?",
                [(mid,) for mid in matched_job_ids],
            )

    def stats(self) -> dict:
        """Return basic statistics for logging / monitoring."""
        with self._connect() as conn:
            return {
                "companies": conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
                "jobs": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                "matched_jobs": conn.execute("SELECT COUNT(*) FROM matched_jobs").fetchone()[0],
                "notified": conn.execute(
                    "SELECT COUNT(*) FROM matched_jobs WHERE notified=1"
                ).fetchone()[0],
            }
