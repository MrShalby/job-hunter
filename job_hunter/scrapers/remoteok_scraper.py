"""
job_hunter.scrapers.remoteok_scraper
--------------------------------------
RemoteOK job scraper.

RemoteOK exposes a public JSON API at ``https://remoteok.com/api``
which returns all listings without authentication.  This scraper
prefers the API path (fast, reliable) and falls back to HTML
scraping if the API is unavailable.
"""

from __future__ import annotations

import logging
from datetime import datetime, date
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import aiohttp
from bs4 import BeautifulSoup

from job_hunter.scrapers.base_scraper import BaseScraper, ScrapedJob

logger = logging.getLogger(__name__)


class RemoteOKScraper(BaseScraper):
    """
    Scrapes remote jobs from RemoteOK.

    Prefers the JSON API (no browser needed). Falls back to
    Playwright-based HTML scraping if the API is blocked.

    Args:
        max_retries: Retry attempts.
        rate_limit:  Seconds between requests.
        timeout:     Playwright timeout in ms (for HTML fallback).
    """

    API_URL = "https://remoteok.com/api"
    BASE_URL = "https://remoteok.com"

    def __init__(
        self,
        max_retries: int = 3,
        rate_limit: float = 2.0,
        timeout: int = 60_000,
    ) -> None:
        super().__init__(
            max_retries=max_retries,
            rate_limit=rate_limit,
            timeout=timeout,
        )

    @property
    def source_name(self) -> str:
        return "remoteok"

    # ------------------------------------------------------------------
    # Public API — override base to try JSON first
    # ------------------------------------------------------------------

    async def scrape(self, url: str = "") -> List[ScrapedJob]:  # type: ignore[override]
        """
        Scrape RemoteOK, preferring the JSON API.

        Args:
            url: Ignored (kept for interface compatibility). The API
                 URL is used by default.

        Returns:
            List of validated ScrapedJob instances.
        """
        jobs = await self._scrape_api()
        if jobs:
            return self._deduplicate(jobs)

        # Fallback to HTML scraping via base class
        logger.info("[remoteok] API unavailable — falling back to HTML scraping.")
        return await super().scrape(self.BASE_URL)

    # ------------------------------------------------------------------
    # JSON API path (preferred)
    # ------------------------------------------------------------------

    async def _scrape_api(self) -> List[ScrapedJob]:
        """Fetch jobs from the RemoteOK JSON API."""
        headers = {
            "User-Agent": self._random_user_agent(),
            "Accept": "application/json",
        }

        try:
            async with aiohttp.ClientSession(headers=headers) as session:
                async with session.get(
                    self.API_URL,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    if resp.status != 200:
                        logger.warning("[remoteok] API returned %d", resp.status)
                        return []

                    data = await resp.json(content_type=None)

        except Exception as exc:
            logger.warning("[remoteok] API request failed: %s", exc)
            return []

        # First element is metadata, skip it
        if isinstance(data, list) and len(data) > 1:
            data = data[1:]

        jobs: List[ScrapedJob] = []
        for item in data:
            try:
                job = self._parse_api_item(item)
                if job:
                    jobs.append(job)
            except Exception as exc:
                logger.debug("[remoteok] Failed to parse API item: %s", exc)

        logger.info("[remoteok] API returned %d valid jobs.", len(jobs))
        return jobs

    def _parse_api_item(self, item: Dict[str, Any]) -> Optional[ScrapedJob]:
        """Parse a single item from the RemoteOK JSON API."""
        title = item.get("position", "").strip()
        if not title or len(title) < 3:
            return None

        company = item.get("company", "Unknown").strip()
        location = item.get("location", "Remote").strip() or "Remote"

        # Build canonical URL
        slug = item.get("slug", "")
        url = f"{self.BASE_URL}/remote-jobs/{slug}" if slug else item.get("url", "")
        if not url:
            return None

        # Parse salary
        salary_min = self._safe_int(item.get("salary_min"))
        salary_max = self._safe_int(item.get("salary_max"))

        # Parse date
        posted_date: Optional[date] = None
        date_str = item.get("date")
        if date_str:
            try:
                posted_date = datetime.fromisoformat(
                    date_str.replace("Z", "+00:00")
                ).date()
            except (ValueError, AttributeError):
                pass

        # Tags as requirements
        tags = item.get("tags", [])
        requirements = {"tags": tags} if tags else None

        # Description
        description = item.get("description", "")
        if isinstance(description, str):
            # Strip HTML tags from the API description
            description = BeautifulSoup(description, "html.parser").get_text(
                separator=" ", strip=True
            )

        return ScrapedJob(
            title=title,
            company=company,
            location=location,
            description=description[:5000],
            salary_min=salary_min,
            salary_max=salary_max,
            url=url,
            posted_date=posted_date,
            source="remoteok",
            requirements=requirements,
        )

    # ------------------------------------------------------------------
    # HTML fallback (Playwright-based)
    # ------------------------------------------------------------------

    async def _scrape_page(self, page: Any, url: str) -> List[ScrapedJob]:
        """Fallback HTML scraper for RemoteOK."""
        # Scroll to trigger lazy loading
        for _ in range(5):
            await page.evaluate("window.scrollBy(0, 800)")
            await page.wait_for_timeout(500)

        html = await page.content()
        soup = BeautifulSoup(html, "lxml")
        jobs: List[ScrapedJob] = []

        rows = soup.select("tr.job")
        if not rows:
            rows = soup.select("tr[data-slug]")

        for row in rows:
            try:
                job = self._parse_html_row(row)
                if job:
                    jobs.append(job)
            except Exception as exc:
                logger.debug("[remoteok] Failed to parse HTML row: %s", exc)

        return jobs

    def _parse_html_row(self, row: Any) -> Optional[ScrapedJob]:
        """Parse a single table row from the RemoteOK HTML page."""
        title_el = row.select_one("h2, td.company_and_position h2")
        title = title_el.get_text(strip=True) if title_el else None
        if not title or len(title) < 3:
            return None

        company_el = row.select_one("h3, td.company_and_position h3")
        company = company_el.get_text(strip=True) if company_el else "Unknown"

        slug = row.get("data-slug", "")
        url = f"{self.BASE_URL}/remote-jobs/{slug}" if slug else ""
        if not url:
            link_el = row.select_one("a[href*='/remote-jobs/']")
            if link_el:
                url = f"{self.BASE_URL}{link_el['href']}"

        if not url:
            return None

        # Tags
        tag_els = row.select("div.tags a.tag, td.tags a")
        tags = [t.get_text(strip=True) for t in tag_els if t.get_text(strip=True)]

        return ScrapedJob(
            title=title,
            company=company,
            location="Remote",
            url=url,
            source="remoteok",
            requirements={"tags": tags} if tags else None,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_int(value: Any) -> Optional[int]:
        """Convert a value to int, returning None on failure."""
        if value is None:
            return None
        try:
            n = int(value)
            return n if n > 0 else None
        except (ValueError, TypeError):
            return None
