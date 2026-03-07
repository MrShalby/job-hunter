"""
career_page_detector.py
-----------------------
Given a company's main website URL, detects their career page by probing
common path patterns. Falls back to a basic Google-search-style heuristic
for harder cases.

This module uses only requests (no JS rendering needed for URL discovery).
"""

import logging
from urllib.parse import urljoin, urlparse

import requests

from utils import create_session, retry

logger = logging.getLogger(__name__)


# Common career page path candidates ordered by likelihood
_CAREER_PATHS = [
    "/careers",
    "/jobs",
    "/join-us",
    "/work-with-us",
    "/careers/jobs",
    "/careers/openings",
    "/open-positions",
    "/job-openings",
    "/opportunities",
    "/positions",
    "/hiring",
    "/team/join",
    "/about/careers",
    "/company/careers",
    "/en/careers",
    "/us/careers",
]


class CareerPageDetector:
    """Probes common URL patterns to find a company's career page."""

    def __init__(self, timeout: int = 10):
        self._session = create_session(retries=2, timeout=timeout)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect(self, base_url: str) -> str | None:
        """
        Try to find a live career page for the given base URL.

        Args:
            base_url: Company website (e.g. "https://example.com").

        Returns:
            The first responsive career page URL, or None if none found.
        """
        # Normalise
        if not base_url.startswith(("http://", "https://")):
            base_url = "https://" + base_url
        base_url = base_url.rstrip("/")

        for path in _CAREER_PATHS:
            candidate = base_url + path
            if self._is_live(candidate):
                logger.info("Career page found: %s", candidate)
                return candidate

        logger.debug("No career page detected for %s", base_url)
        return None

    def detect_many(
        self, companies: list  # list[Company] - avoid circular import
    ) -> list:
        """
        Run detection for a list of Company objects.

        Mutates the career_url field in-place on each company object and
        returns only companies where a career page was found.
        """
        found = []
        for company in companies:
            # Skip if already detected in a previous run
            if company.career_url and self._is_live(company.career_url):
                logger.debug("Reusing cached career URL for %s", company.name)
                found.append(company)
                continue

            url = self.detect(company.website)
            if url:
                company.career_url = url
                found.append(company)

        logger.info(
            "Career pages found: %d / %d companies", len(found), len(companies)
        )
        return found

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @retry(times=2, delay=1.0, exceptions=(requests.RequestException,))
    def _is_live(self, url: str) -> bool:
        """
        Return True if the URL responds with a non-error HTTP status.
        Uses HEAD first for speed; falls back to GET if HEAD is blocked.
        """
        try:
            resp = self._session.head(url, allow_redirects=True)
            if resp.status_code < 400:
                return True
            # Some servers block HEAD; try GET
            if resp.status_code in (405, 501):
                resp = self._session.get(url, allow_redirects=True)
                return resp.status_code < 400
            return False
        except requests.RequestException:
            return False
