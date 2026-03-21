"""
job_hunter.agents.discovery_agent
-----------------------------------
JobDiscoveryAgent — orchestrates multi-source job scraping.

Coordinates the LinkedIn, Indeed, and RemoteOK scrapers (and any
future scrapers) to discover new job postings, validate them,
and persist them to the database.

Pipeline:
    1. Receive search criteria from the shared context
    2. Fan out scraping tasks across all enabled sources
    3. Merge, deduplicate, and validate results
    4. Persist new jobs to the PostgreSQL ``jobs`` + ``companies`` tables
    5. Return summary statistics

Usage::

    agent = JobDiscoveryAgent(
        groq_api_key="...",
        search_keywords=["Python Developer", "Backend Engineer"],
        search_location="Canada",
    )
    result = await agent.run(context={"user_id": 1})
    print(result.data)  # {"total_found": 42, "new_jobs": 35, ...}
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Set

from job_hunter.agents.base import AgentResult, BaseAgent
from job_hunter.scrapers.base_scraper import ScrapedJob
from job_hunter.scrapers.linkedin_scraper import LinkedInScraper
from job_hunter.scrapers.indeed_scraper import IndeedScraper
from job_hunter.scrapers.remoteok_scraper import RemoteOKScraper

logger = logging.getLogger(__name__)


class JobDiscoveryAgent(BaseAgent):
    """
    Multi-source job discovery agent.

    Fans out search queries to multiple scraper backends, merges
    and deduplicates results, and (optionally) persists them to
    the database.

    Args:
        search_keywords:  List of search terms to query.
        search_location:  Location filter string (e.g. "Canada").
        remote_only:      If True, only search for remote positions.
        enabled_sources:  Set of source names to use. Defaults to all.
        max_pages:        Number of result pages per source (default 2).
        timeout:          Max seconds for the entire agent to run.
        retries:          Number of retry attempts.
    """

    ALL_SOURCES = {"linkedin", "indeed", "remoteok"}

    def __init__(
        self,
        search_keywords: Optional[List[str]] = None,
        search_location: str = "",
        remote_only: bool = False,
        enabled_sources: Optional[Set[str]] = None,
        max_pages: int = 2,
        timeout: Optional[float] = 300.0,
        retries: int = 1,
    ) -> None:
        super().__init__(name="JobDiscovery", timeout=timeout, retries=retries)
        self._keywords = search_keywords or ["Software Engineer"]
        self._location = search_location
        self._remote_only = remote_only
        self._enabled_sources = enabled_sources or self.ALL_SOURCES
        self._max_pages = max_pages

        # Instantiate scrapers
        self._scrapers: Dict[str, Any] = {}
        if "linkedin" in self._enabled_sources:
            self._scrapers["linkedin"] = LinkedInScraper()
        if "indeed" in self._enabled_sources:
            self._scrapers["indeed"] = IndeedScraper()
        if "remoteok" in self._enabled_sources:
            self._scrapers["remoteok"] = RemoteOKScraper()

    # ------------------------------------------------------------------
    # Main execution
    # ------------------------------------------------------------------

    async def execute(self, context: Dict[str, Any]) -> AgentResult:
        """
        Discover jobs from all enabled sources.

        Context keys consumed:
            - ``search_keywords`` (list[str]): override search terms.
            - ``search_location`` (str): override location filter.
            - ``preferred_roles`` (list[str]): from ProfileAnalysis.

        Context keys produced:
            Dict with ``total_found``, ``new_jobs``, ``by_source``, and
            ``jobs`` (list of ScrapedJob dicts).

        Returns:
            AgentResult with discovery summary and job list.
        """
        # Allow context to override defaults
        keywords = context.get("search_keywords", self._keywords)
        location = context.get("search_location", self._location)

        # Use profile preferred_roles if available
        profile_data = context.get("ProfileAnalysis", {})
        if isinstance(profile_data, dict):
            pref_roles = profile_data.get("preferred_roles") or profile_data.get("career_goals")
            if pref_roles and isinstance(pref_roles, list):
                keywords = list(set(keywords + pref_roles[:3]))

        logger.info(
            "Starting job discovery: keywords=%s, location='%s', sources=%s",
            keywords, location, list(self._scrapers.keys()),
        )

        # Fan out scraping tasks
        all_jobs: List[ScrapedJob] = []
        source_counts: Dict[str, int] = {}

        tasks = []
        for source_name, scraper in self._scrapers.items():
            task = asyncio.create_task(
                self._scrape_source(scraper, source_name, keywords, location),
                name=f"scrape_{source_name}",
            )
            tasks.append((source_name, task))

        # Collect results
        for source_name, task in tasks:
            try:
                jobs = await task
                source_counts[source_name] = len(jobs)
                all_jobs.extend(jobs)
                logger.info("[%s] Returned %d jobs.", source_name, len(jobs))
            except Exception as exc:
                source_counts[source_name] = 0
                logger.error("[%s] Scraping failed: %s", source_name, exc)

        # Global deduplication by URL
        deduped = self._global_deduplicate(all_jobs)
        logger.info(
            "Discovery complete: %d total, %d after global dedup.",
            len(all_jobs), len(deduped),
        )

        summary = {
            "total_found": len(all_jobs),
            "unique_jobs": len(deduped),
            "by_source": source_counts,
            "keywords_used": keywords,
            "location": location,
            "jobs": [job.model_dump() for job in deduped],
        }

        return self.success(summary) if deduped else self.success(summary)

    # ------------------------------------------------------------------
    # Per-source scraping
    # ------------------------------------------------------------------

    async def _scrape_source(
        self,
        scraper: Any,
        source_name: str,
        keywords: List[str],
        location: str,
    ) -> List[ScrapedJob]:
        """
        Run paginated scraping for a single source across all keywords.

        Returns:
            Combined list of ScrapedJob from this source.
        """
        jobs: List[ScrapedJob] = []

        # RemoteOK has a single API endpoint — no pagination/keyword URLs
        if source_name == "remoteok":
            result = await scraper.scrape()
            # Filter by keyword relevance
            for keyword in keywords:
                kw_lower = keyword.lower()
                matched = [
                    j for j in result
                    if kw_lower in j.title.lower()
                    or kw_lower in j.description.lower()
                ]
                jobs.extend(matched)
            return jobs

        # LinkedIn / Indeed: paginate per keyword
        for keyword in keywords:
            for page_num in range(self._max_pages):
                url = scraper.build_search_url(
                    keywords=keyword,
                    location=location,
                    remote=self._remote_only,
                    page=page_num,
                )
                page_jobs = await scraper.scrape(url)
                jobs.extend(page_jobs)

                # Stop paging if we got fewer results than expected
                if len(page_jobs) < 5:
                    break

        return jobs

    # ------------------------------------------------------------------
    # Deduplication
    # ------------------------------------------------------------------

    @staticmethod
    def _global_deduplicate(jobs: List[ScrapedJob]) -> List[ScrapedJob]:
        """Remove duplicate jobs based on URL across all sources."""
        seen: set[str] = set()
        unique: List[ScrapedJob] = []
        for job in jobs:
            key = job.url.rstrip("/").lower()
            if key not in seen:
                seen.add(key)
                unique.append(job)
        return unique
