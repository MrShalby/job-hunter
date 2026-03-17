"""
job_scraper.py
--------------
Scrapes job listings from career pages using Playwright (headless Chromium).

Strategy:
  1. Load the career page with Playwright (handles JS-rendered pages).
  2. Extract job listing items using candidate CSS selectors.
  3. For each listing, parse title, location, description, and apply link.
  4. Return a list of JobListing objects.
"""

import asyncio
import logging
import re
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from models import JobListing
from utils import clean_text, truncate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Selector heuristics
# ---------------------------------------------------------------------------

# CSS selectors tried in order to locate job listing containers
_JOB_CONTAINER_SELECTORS = [
    "[data-job]",
    "[class*='job-card']",
    "[class*='job_card']",
    "[class*='JobCard']",
    "[class*='position']",
    "[class*='listing']",
    "[class*='opening']",
    "[class*='opportunity']",
    "li[class*='job']",
    "article[class*='job']",
    "div[class*='job']",
    "tr[class*='job']",
]

# CSS selectors for the job title within a container
_TITLE_SELECTORS = [
    "h1", "h2", "h3", "h4",
    "[class*='title']",
    "[class*='name']",
    "[class*='role']",
    "a",
]

# CSS selectors for the location
_LOCATION_SELECTORS = [
    "[class*='location']",
    "[class*='city']",
    "[class*='region']",
    "[class*='place']",
    "[data-location]",
]


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------

class BaseAdapter:
    """Base class for site-specific scraping strategies."""
    def matches(self, url: str) -> bool: return False
    async def extract(self, page, base_url: str) -> list[JobListing]: return []

class GreenhouseAdapter(BaseAdapter):
    def matches(self, url: str) -> bool: return "boards.greenhouse.io" in url
    async def extract(self, page, base_url: str) -> list[JobListing]:
        listings = []
        # Wait for job row selector
        try:
            await page.wait_for_selector(".opening", timeout=5000)
            rows = await page.query_selector_all(".opening")
            for row in rows:
                link_el = await row.query_selector("a")
                title = await link_el.inner_text()
                href = await link_el.get_attribute("href")
                loc_el = await row.query_selector(".location")
                location = await loc_el.inner_text() if loc_el else "Remote"
                
                listings.append(JobListing(
                    title=title.strip(),
                    location=location.strip(),
                    description="", # Summary usually requires clicking
                    apply_link=urljoin(base_url, href) if href else ""
                ))
        except: pass
        return listings

class LeverAdapter(BaseAdapter):
    def matches(self, url: str) -> bool: return "jobs.lever.co" in url
    async def extract(self, page, base_url: str) -> list[JobListing]:
        listings = []
        try:
            await page.wait_for_selector(".posting", timeout=5000)
            rows = await page.query_selector_all(".posting")
            for row in rows:
                title_el = await row.query_selector("h5")
                link_el = await row.query_selector("a.posting-btn-submit")
                if not title_el or not link_el: continue
                
                title = await title_el.inner_text()
                href = await link_el.get_attribute("href")
                loc_el = await row.query_selector(".location")
                location = await loc_el.inner_text() if loc_el else "Remote"
                
                listings.append(JobListing(
                    title=title.strip(),
                    location=location.strip(),
                    description="",
                    apply_link=href or ""
                ))
        except: pass
        return listings

# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------

class JobScraper:
    """Playwright-based scraper for career pages."""

    def __init__(self, playwright_timeout: int = 30000):
        self._timeout = playwright_timeout
        self._adapters = [GreenhouseAdapter(), LeverAdapter()]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape(self, career_url: str, base_url: str) -> list[JobListing]:
        """
        Synchronous wrapper around the async scraper.

        Args:
            career_url: Full URL of the career page.
            base_url:   Company's base URL (for resolving relative links).

        Returns:
            List of JobListing objects found on the page.
        """
        return asyncio.run(self._scrape_async(career_url, base_url))

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    async def _scrape_async(self, career_url: str, base_url: str) -> list[JobListing]:
        """Async playwright scraper with adapter support."""
        from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

        listings: list[JobListing] = []

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()

            try:
                await page.goto(career_url, timeout=self._timeout, wait_until="domcontentloaded")
                await page.wait_for_timeout(2000)
                
                # Check for matching adapter
                adapter_found = False
                for adapter in self._adapters:
                    if adapter.matches(career_url):
                        listings = await adapter.extract(page, base_url)
                        if listings:
                            adapter_found = True
                            break
                
                if not adapter_found:
                    html = await page.content()
                    listings = self._parse_html(html, base_url)

            except PlaywrightTimeout:
                logger.warning("Playwright timeout loading '%s'", career_url)
            except Exception as exc:
                logger.error("Playwright error scraping '%s': %s", career_url, exc)
            finally:
                await browser.close()

        logger.info("Scraped %d jobs from %s", len(listings), career_url)
        return listings

    def _parse_html(self, html: str, base_url: str) -> list[JobListing]:
        """
        Parse rendered HTML and extract job listings.
        Tries multiple heuristic selectors before falling back to link-based extraction.
        """
        soup = BeautifulSoup(html, "lxml")

        # Try heuristic container selectors first
        for selector in _JOB_CONTAINER_SELECTORS:
            containers = soup.select(selector)
            if len(containers) >= 2:  # At least 2 suggests we found a listing pattern
                listings = self._extract_from_containers(containers, base_url)
                if listings:
                    return listings

        # Fallback: extract from <a> tags that look like job postings
        return self._fallback_link_extraction(soup, base_url)

    def _extract_from_containers(
        self, containers, base_url: str
    ) -> list[JobListing]:
        """Extract job data from detected container elements."""
        results = []
        seen_titles: set[str] = set()

        for container in containers:
            title = self._find_text(container, _TITLE_SELECTORS)
            if not title or len(title) < 3:
                continue

            # De-duplicate by title
            title_key = title.lower().strip()
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            location = self._find_text(container, _LOCATION_SELECTORS)
            description = clean_text(container.get_text(separator=" "))
            apply_link = self._find_link(container, base_url)

            results.append(
                JobListing(
                    title=title,
                    location=location or "Not specified",
                    description=truncate(description, 2000),
                    apply_link=apply_link or base_url,
                )
            )

        return results

    def _fallback_link_extraction(
        self, soup: BeautifulSoup, base_url: str
    ) -> list[JobListing]:
        """
        Fallback: collect anchor tags whose href/text contains job keywords.
        """
        job_keywords = re.compile(
            r"(engineer|developer|manager|analyst|designer|scientist|"
            r"architect|lead|intern|director|officer|specialist|coordinator)",
            re.IGNORECASE,
        )

        results = []
        seen: set[str] = set()

        for a in soup.find_all("a", href=True):
            text = clean_text(a.get_text())
            href = a["href"]

            if not text or not job_keywords.search(text):
                continue
            if text.lower() in seen:
                continue
            seen.add(text.lower())

            full_url = href if href.startswith("http") else urljoin(base_url, href)
            results.append(
                JobListing(
                    title=text,
                    apply_link=full_url,
                )
            )

        return results

    @staticmethod
    def _find_text(container, selectors: list[str]) -> Optional[str]:
        """Try each selector and return the first non-empty text found."""
        for sel in selectors:
            el = container.select_one(sel)
            if el:
                text = clean_text(el.get_text())
                if text:
                    return text
        return None

    @staticmethod
    def _find_link(container, base_url: str) -> Optional[str]:
        """Return the first href (absolute) found in the container."""
        a = container.find("a", href=True)
        if not a:
            return None
        href = a["href"]
        if href.startswith("http"):
            return href
        return urljoin(base_url, href)
