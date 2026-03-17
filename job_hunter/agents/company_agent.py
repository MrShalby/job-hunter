"""
company_agent.py
----------------
Agent for researching companies, detecting career pages, and identifying platforms.
"""

from agents.base import BaseAgent
from career_page_detector import CareerPageDetector

class CompanyAgent(BaseAgent):
    """
    Enriches company information and detects job boards/platforms.
    """

    def __init__(self, config, db):
        super().__init__(config, db)
        self.detector = CareerPageDetector(timeout=config.request_timeout)

    def research_company(self, company_id: int, company_name: str, website: str):
        """Perform enrichment for a single company."""
        self.log_event("Researching", f"{company_name} ({website})")
        
        # 1. Detect career page
        career_url = self.detector.detect(website)
        
        if career_url:
            # 2. Identify platform (simplified check)
            platform = "unknown"
            if "greenhouse.io" in career_url: platform = "greenhouse"
            elif "lever.co" in career_url: platform = "lever"
            elif "workday.com" in career_url: platform = "workday"
            elif "ashbyhq.com" in career_url: platform = "ashby"
            
            # 3. Save to DB
            with self.db._connect() as conn:
                conn.execute(
                    "UPDATE companies SET career_url = ?, platform = ?, last_scanned_at = datetime('now') WHERE id = ?",
                    (career_url, platform, company_id)
                )
            self.log_event("Enriched", f"Found {platform} career page: {career_url}")
            return career_url, platform
        
        return None, None

    def get_company_context(self, company_name: str) -> str:
        """Fetch rich context for matching (categories, hiring patterns, etc)."""
        # (Future: Can be expanded with web search if needed)
        return f"Company: {company_name}"
