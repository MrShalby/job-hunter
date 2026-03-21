"""
job_hunter.scrapers.base_scraper
---------------------------------
Abstract base class for all job scrapers.

Provides:
    - Pydantic ``ScrapedJob`` model for validated job data
    - Retry logic with exponential backoff (configurable)
    - Rate limiting between requests
    - Rotating user-agent pool
    - Deduplication by URL
    - Playwright browser lifecycle management
    - Structured logging at every stage

Subclasses must implement:
    - ``source_name``   property   (e.g. "linkedin")
    - ``_scrape_page``  coroutine  (platform-specific extraction)
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from abc import ABC, abstractmethod
from datetime import date
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class ScrapedJob(BaseModel):
    """
    Validated job posting produced by any scraper.

    All fields are normalised and validated via Pydantic before
    being passed to the JobDiscoveryAgent for persistence.
    """

    title: str = Field(..., min_length=2, max_length=500)
    company: str = Field(default="Unknown", max_length=255)
    location: str = Field(default="Not specified", max_length=255)
    description: str = Field(default="")
    salary_min: Optional[int] = Field(default=None, ge=0)
    salary_max: Optional[int] = Field(default=None, ge=0)
    url: str = Field(..., min_length=10, max_length=1000)
    posted_date: Optional[date] = None
    source: str = Field(default="unknown", max_length=100)
    requirements: Optional[Dict[str, Any]] = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        """Strip excess whitespace from titles."""
        return " ".join(v.split())

    @field_validator("url")
    @classmethod
    def clean_url(cls, v: str) -> str:
        """Ensure URL has a scheme."""
        if not v.startswith(("http://", "https://")):
            return f"https://{v}"
        return v


# ---------------------------------------------------------------------------
# User-Agent Pool
# ---------------------------------------------------------------------------

_USER_AGENTS: List[str] = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.2 Safari/605.1.15"
    ),
    (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/121.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) "
        "Gecko/20100101 Firefox/123.0"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.3; rv:123.0) "
        "Gecko/20100101 Firefox/123.0"
    ),
]


# ---------------------------------------------------------------------------
# Base Scraper
# ---------------------------------------------------------------------------

class BaseScraper(ABC):
    """
    Abstract scraper with retry, rate-limiting, and deduplication.

    Args:
        max_retries:    Number of retry attempts per page (default 3).
        rate_limit:     Minimum seconds between requests (default 2.0).
        timeout:        Playwright page load timeout in ms (default 60 000).
        headless:       Run browser in headless mode (default True).
    """

    def __init__(
        self,
        max_retries: int = 3,
        rate_limit: float = 2.0,
        timeout: int = 60_000,
        headless: bool = True,
    ) -> None:
        self.max_retries = max_retries
        self.rate_limit = rate_limit
        self.timeout = timeout
        self.headless = headless
        self._seen_urls: Set[str] = set()
        self._last_request_time: float = 0.0

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Short identifier for the scraper source (e.g. 'linkedin')."""
        ...

    @abstractmethod
    async def _scrape_page(self, page: Any, url: str) -> List[ScrapedJob]:
        """
        Extract job listings from a loaded Playwright page.

        Args:
            page: Playwright Page object (already navigated).
            url:  The URL that was loaded.

        Returns:
            List of ScrapedJob instances.
        """
        ...

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def scrape(self, url: str) -> List[ScrapedJob]:
        """
        Scrape job listings from *url* with retries and deduplication.

        Returns:
            De-duplicated list of validated ScrapedJob instances.
        """
        from playwright.async_api import async_playwright

        logger.info("[%s] Scraping %s …", self.source_name, url)

        for attempt in range(1, self.max_retries + 1):
            await self._rate_limit_wait()

            try:
                async with async_playwright() as pw:
                    browser = await pw.chromium.launch(headless=self.headless)
                    context = await browser.new_context(
                        user_agent=self._random_user_agent(),
                        viewport={"width": 1920, "height": 1080},
                    )
                    page = await context.new_page()

                    try:
                        await page.goto(url, timeout=self.timeout, wait_until="domcontentloaded")
                        # Allow JS frameworks to render
                        await page.wait_for_timeout(3000)

                        raw_jobs = await self._scrape_page(page, url)
                        deduped = self._deduplicate(raw_jobs)

                        logger.info(
                            "[%s] Found %d jobs (%d after dedup) on attempt %d",
                            self.source_name, len(raw_jobs), len(deduped), attempt,
                        )
                        return deduped

                    finally:
                        await browser.close()

            except Exception as exc:
                logger.warning(
                    "[%s] Attempt %d/%d failed for %s: %s",
                    self.source_name, attempt, self.max_retries, url, exc,
                )
                if attempt < self.max_retries:
                    backoff = min(2 ** attempt, 30)
                    logger.info("[%s] Retrying in %ds …", self.source_name, backoff)
                    await asyncio.sleep(backoff)

        logger.error(
            "[%s] All %d attempts failed for %s",
            self.source_name, self.max_retries, url,
        )
        return []

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _deduplicate(self, jobs: List[ScrapedJob]) -> List[ScrapedJob]:
        """Remove jobs whose URL has already been seen."""
        unique: List[ScrapedJob] = []
        for job in jobs:
            if job.url not in self._seen_urls:
                self._seen_urls.add(job.url)
                unique.append(job)
        return unique

    async def _rate_limit_wait(self) -> None:
        """Enforce minimum delay between requests."""
        elapsed = time.monotonic() - self._last_request_time
        if elapsed < self.rate_limit:
            delay = self.rate_limit - elapsed
            logger.debug("[%s] Rate-limiting: sleeping %.1fs", self.source_name, delay)
            await asyncio.sleep(delay)
        self._last_request_time = time.monotonic()

    @staticmethod
    def _random_user_agent() -> str:
        """Return a random desktop user-agent string."""
        return random.choice(_USER_AGENTS)

    def reset_seen(self) -> None:
        """Clear the deduplication set (useful between runs)."""
        self._seen_urls.clear()
