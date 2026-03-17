"""
scraper_agent.py
----------------
Agent responsible for orchestrating job scraping and persisting results.
"""

import time
from agents.base import BaseAgent
from job_scraper import JobScraper

class ScraperAgent(BaseAgent):
    """
    Manages the scraping process, handles retries, and logs performance.
    """

    def __init__(self, config, db):
        super().__init__(config, db)
        self.scraper = JobScraper(playwright_timeout=config.playwright_timeout)

    def scrape_jobs(self, company_id: int, company_name: str, career_url: str, base_url: str):
        """Scrapes jobs with retries and logging."""
        max_retries = 3
        start_time = time.time()
        
        for attempt in range(max_retries):
            try:
                jobs = self.scraper.scrape(career_url, base_url)
                duration = int((time.time() - start_time) * 1000)
                self.db.log_scrape(career_url, "SUCCESS", duration_ms=duration)
                
                # Persist
                new_jobs = []
                for job in jobs:
                    job_id = self.db.insert_job(company_id, job.title, job.location, job.description, job.apply_link)
                    if job_id is not None:
                        new_jobs.append({"id": job_id, "job": job})
                return new_jobs
            except Exception as e:
                if attempt == max_retries - 1:
                    duration = int((time.time() - start_time) * 1000)
                    self.db.log_scrape(career_url, "FAILED", error_message=str(e), duration_ms=duration)
                    self.log_event("Scrape Failed", f"{company_name}: {str(e)}")
                time.sleep(2)
        return []
