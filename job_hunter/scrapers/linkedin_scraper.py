"""
job_hunter.scrapers.linkedin_scraper
--------------------------------------
LinkedIn job search scraper using Playwright + BeautifulSoup.

Scrapes the public LinkedIn job search results page.  This does NOT
require authentication — it uses the guest-accessible search URL::

    https://www.linkedin.com/jobs/search/?keywords=...&location=...

Note:
    LinkedIn aggressively rate-limits and blocks automated scraping.
    Use generous delays and consider rotating proxies in production.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from job_hunter.scrapers.base_scraper import BaseScraper, ScrapedJob

logger = logging.getLogger(__name__)


class LinkedInScraper(BaseScraper):
    """
    Scrapes LinkedIn's public job search results.

    Args:
        max_retries: Retry attempts per page.
        rate_limit:  Seconds between requests (higher recommended for LinkedIn).
        timeout:     Playwright timeout in ms.
    """

    BASE_URL = "https://www.linkedin.com/jobs/search/"

    def __init__(
        self,
        max_retries: int = 3,
        rate_limit: float = 5.0,
        timeout: int = 60_000,
    ) -> None:
        super().__init__(
            max_retries=max_retries,
            rate_limit=rate_limit,
            timeout=timeout,
        )

    @property
    def source_name(self) -> str:
        return "linkedin"

    # ------------------------------------------------------------------
    # URL builder
    # ------------------------------------------------------------------

    def build_search_url(
        self,
        keywords: str,
        location: str = "",
        remote: bool = False,
        page: int = 0,
    ) -> str:
        """
        Build a LinkedIn job search URL.

        Args:
            keywords: Search query (e.g. "Python Developer").
            location: Location filter (e.g. "Canada").
            remote:   If True, filter for remote jobs only.
            page:     Results page (0-indexed, 25 results per page).

        Returns:
            Complete LinkedIn search URL.
        """
        params = [f"keywords={quote_plus(keywords)}"]
        if location:
            params.append(f"location={quote_plus(location)}")
        if remote:
            params.append("f_WT=2")  # LinkedIn remote filter
        if page > 0:
            params.append(f"start={page * 25}")

        return f"{self.BASE_URL}?{'&'.join(params)}"

    # ------------------------------------------------------------------
    # Scraping implementation
    # ------------------------------------------------------------------

    async def _scrape_page(self, page: Any, url: str) -> List[ScrapedJob]:
        """Extract job cards from LinkedIn search results."""
        # Scroll to load lazy-loaded cards
        for _ in range(3):
            await page.evaluate("window.scrollBy(0, 1000)")
            await page.wait_for_timeout(1000)

        html = await page.content()
        soup = BeautifulSoup(html, "lxml")
        jobs: List[ScrapedJob] = []

        # LinkedIn uses several card selectors depending on the page variant
        card_selectors = [
            "div.base-card",
            "li.jobs-search-results__list-item",
            "div.job-search-card",
            "[data-tracking-control-name='public_jobs_jserp-result_search-card']",
        ]

        cards: list = []
        for selector in card_selectors:
            cards = soup.select(selector)
            if cards:
                break

        if not cards:
            logger.warning("[linkedin] No job cards found on page.")
            return jobs

        for card in cards:
            try:
                job = self._parse_card(card)
                if job:
                    jobs.append(job)
            except Exception as exc:
                logger.debug("[linkedin] Failed to parse card: %s", exc)

        return jobs

    def _parse_card(self, card: Any) -> Optional[ScrapedJob]:
        """Parse a single LinkedIn job card element."""
        # Title
        title_el = card.select_one(
            "h3.base-search-card__title, "
            "a.base-card__full-link, "
            "span.sr-only"
        )
        title = title_el.get_text(strip=True) if title_el else None
        if not title or len(title) < 3:
            return None

        # Company
        company_el = card.select_one(
            "h4.base-search-card__subtitle, "
            "a.hidden-nested-link"
        )
        company = company_el.get_text(strip=True) if company_el else "Unknown"

        # Location
        location_el = card.select_one(
            "span.job-search-card__location, "
            "span.base-search-card__metadata"
        )
        location = location_el.get_text(strip=True) if location_el else "Not specified"

        # URL
        link_el = card.select_one("a[href*='/jobs/view/'], a.base-card__full-link")
        job_url = ""
        if link_el and link_el.get("href"):
            href = link_el["href"]
            job_url = href if href.startswith("http") else urljoin("https://www.linkedin.com", href)
            # Strip tracking params
            job_url = re.sub(r"\?.*$", "", job_url)

        if not job_url:
            return None

        return ScrapedJob(
            title=title,
            company=company,
            location=location,
            url=job_url,
            source="linkedin",
        )
