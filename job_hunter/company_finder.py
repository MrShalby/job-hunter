"""
company_finder.py
-----------------
Loads company data from a CSV file and filters by the target country.

Expected CSV columns:
  company_name, website, country

Companies are bulk-upserted into the SQLite database so that all
downstream modules can work directly with DB rows.
"""

import csv
import logging
from pathlib import Path
from typing import Optional

from database import Database
from utils import normalize_url, is_valid_url

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

from pydantic import BaseModel, Field


class Company(BaseModel):
    """Lightweight company record used within the pipeline."""

    id: int = -1
    name: str
    website: str
    country: str
    career_url: Optional[str] = None


# ---------------------------------------------------------------------------
# Finder
# ---------------------------------------------------------------------------

class CompanyFinder:
    """Reads companies.csv, stores them in the DB, and returns country-filtered list."""

    def __init__(self, db: Database, csv_path: str = "companies.csv"):
        self._db = db
        self._csv_path = Path(csv_path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_and_filter(self, country: str, limit: Optional[int] = None) -> list[Company]:
        """
        1. Import companies from CSV into the database (idempotent / upsert).
        2. Return companies matching *country* (case-insensitive).

        Args:
            country: Target country name (e.g. "Canada").
            limit:   Optional max number of companies to return.

        Returns:
            List of Company objects with their DB IDs populated.
        """
        self._import_csv()
        rows = self._db.get_companies_by_country(country)

        companies: list[Company] = []
        for row in rows:
            companies.append(
                Company(
                    id=row["id"],
                    name=row["name"],
                    website=row["website"],
                    country=row["country"],
                    career_url=row["career_url"],
                )
            )

        if limit:
            companies = companies[:limit]

        logger.info(
            "Loaded %d companies in '%s' (limit=%s)", len(companies), country, limit
        )
        return companies

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _import_csv(self) -> None:
        """Parse the CSV and upsert each company into the database."""
        if not self._csv_path.exists():
            logger.warning("CSV file not found at '%s'; skipping import.", self._csv_path)
            return

        imported = 0
        skipped = 0

        with open(self._csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self._validate_columns(reader.fieldnames or [])

            for row in reader:
                name = (row.get("company_name") or "").strip()
                website = normalize_url((row.get("website") or "").strip())
                country = (row.get("country") or "").strip()

                if not name or not website or not country:
                    skipped += 1
                    continue

                if not is_valid_url(website):
                    logger.debug("Skipping invalid URL for '%s': %s", name, website)
                    skipped += 1
                    continue

                self._db.upsert_company(name, website, country)
                imported += 1

        logger.info("CSV import complete — %d imported, %d skipped", imported, skipped)

    @staticmethod
    def _validate_columns(fieldnames: list[str]) -> None:
        required = {"company_name", "website", "country"}
        missing = required - set(fieldnames)
        if missing:
            raise ValueError(
                f"companies.csv is missing required columns: {missing}. "
                f"Found columns: {fieldnames}"
            )
