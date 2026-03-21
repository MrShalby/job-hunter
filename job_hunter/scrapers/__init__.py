"""
job_hunter.scrapers
--------------------
Multi-source web scrapers for the AI Job Hunting Agent.

Exports:
    - BaseScraper        — Abstract base with retry logic, rate limiting
    - LinkedInScraper    — LinkedIn job search
    - IndeedScraper      — Indeed job search
    - RemoteOKScraper    — RemoteOK API / scraper
"""

from job_hunter.scrapers.base_scraper import BaseScraper, ScrapedJob
from job_hunter.scrapers.linkedin_scraper import LinkedInScraper
from job_hunter.scrapers.indeed_scraper import IndeedScraper
from job_hunter.scrapers.remoteok_scraper import RemoteOKScraper

__all__ = [
    "BaseScraper",
    "ScrapedJob",
    "LinkedInScraper",
    "IndeedScraper",
    "RemoteOKScraper",
]
