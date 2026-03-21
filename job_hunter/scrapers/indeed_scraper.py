"""
job_hunter.scrapers.indeed_scraper
------------------------------------
Indeed job search scraper using Playwright + BeautifulSoup.

Scrapes the public Indeed search results page::

    https://www.indeed.com/jobs?q=...&l=...

Indeed renders most content server-side, so a simple page load
followed by HTML parsing is usually sufficient.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from job_hunter.scrapers.base_scraper import BaseScraper, ScrapedJob

logger = logging.getLogger(__name__)


class IndeedScraper(BaseScraper):
    """
    Scrapes Indeed job search results.

    Args:
        country:     Country code for Indeed domain (default "com").
        max_retries: Retry attempts per page.
        rate_limit:  Seconds between requests.
        timeout:     Playwright timeout in ms.
    """

    def __init__(
        self,
        country: str = "com",
        max_retries: int = 3,
        rate_limit: float = 3.0,
        timeout: int = 60_000,
    ) -> None:
        super().__init__(
            max_retries=max_retries,
            rate_limit=rate_limit,
            timeout=timeout,
        )
        self._base_url = f"https://www.indeed.{country}"

    @property
    def source_name(self) -> str:
        return "indeed"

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
        Build an Indeed job search URL.

        Args:
            keywords: Search query (e.g. "Software Engineer").
            location: Location filter.
            remote:   If True, append remote filter.
            page:     Results page (0-indexed, 10 results per page).

        Returns:
            Complete Indeed search URL.
        """
        params = [f"q={quote_plus(keywords)}"]
        if location:
            params.append(f"l={quote_plus(location)}")
        if remote:
            params.append("remotejob=032b3046-06a3-4876-8dfd-474eb5e7ed11")
        if page > 0:
            params.append(f"start={page * 10}")

        return f"{self._base_url}/jobs?{'&'.join(params)}"

    # ------------------------------------------------------------------
    # Scraping implementation
    # ------------------------------------------------------------------

    async def _scrape_page(self, page: Any, url: str) -> List[ScrapedJob]:
        """Extract job listings from Indeed search results HTML."""
        html = await page.content()
        soup = BeautifulSoup(html, "lxml")
        jobs: List[ScrapedJob] = []

        # Indeed wraps each result in a card-like div/td
        card_selectors = [
            "div.job_seen_beacon",
            "div.jobsearch-SerpJobCard",
            "td.resultContent",
            "div[data-jk]",
        ]

        cards: list = []
        for selector in card_selectors:
            cards = soup.select(selector)
            if cards:
                break

        if not cards:
            logger.warning("[indeed] No job cards found on page.")
            return jobs

        for card in cards:
            try:
                job = self._parse_card(card)
                if job:
                    jobs.append(job)
            except Exception as exc:
                logger.debug("[indeed] Failed to parse card: %s", exc)

        return jobs

    def _parse_card(self, card: Any) -> Optional[ScrapedJob]:
        """Parse a single Indeed job result card."""
        # Title
        title_el = card.select_one(
            "h2.jobTitle a, "
            "a.jcs-JobTitle, "
            "h2.jobTitle span[title]"
        )
        title: Optional[str] = None
        if title_el:
            title = title_el.get("title") or title_el.get_text(strip=True)
        if not title or len(title) < 3:
            return None

        # Company name
        company_el = card.select_one(
            "span[data-testid='company-name'], "
            "span.companyName, "
            "span.company"
        )
        company = company_el.get_text(strip=True) if company_el else "Unknown"

        # Location
        location_el = card.select_one(
            "div[data-testid='text-location'], "
            "div.companyLocation, "
            "span.location"
        )
        location = location_el.get_text(strip=True) if location_el else "Not specified"

        # Salary (if shown)
        salary_min, salary_max = None, None
        salary_el = card.select_one(
            "div.salary-snippet-container, "
            "div[data-testid='attribute_snippet_testid'], "
            "span.salaryText"
        )
        if salary_el:
            salary_min, salary_max = self._parse_salary(salary_el.get_text())

        # URL
        link_el = card.select_one("a[href*='/rc/clk'], a.jcs-JobTitle, h2.jobTitle a")
        job_url = ""
        if link_el and link_el.get("href"):
            href = link_el["href"]
            if href.startswith("http"):
                job_url = href
            else:
                job_url = urljoin(self._base_url, href)

        # Try data-jk attribute for job key
        if not job_url:
            jk = card.get("data-jk") or card.parent.get("data-jk", "") if card.parent else ""
            if jk:
                job_url = f"{self._base_url}/viewjob?jk={jk}"

        if not job_url:
            return None

        # Strip tracking params after the job key
        job_url = re.sub(r"&.*$", "", job_url)

        return ScrapedJob(
            title=title,
            company=company,
            location=location,
            salary_min=salary_min,
            salary_max=salary_max,
            url=job_url,
            source="indeed",
        )

    @staticmethod
    def _parse_salary(text: str) -> tuple[Optional[int], Optional[int]]:
        """
        Extract salary range from text like '$80,000 - $120,000 a year'.

        Returns:
            Tuple of (min, max) as integers, or (None, None).
        """
        # Find all dollar amounts
        amounts = re.findall(r"\$[\d,]+", text)
        if not amounts:
            return None, None

        cleaned = [int(a.replace("$", "").replace(",", "")) for a in amounts]

        if len(cleaned) >= 2:
            return min(cleaned), max(cleaned)
        if len(cleaned) == 1:
            return cleaned[0], cleaned[0]
        return None, None
