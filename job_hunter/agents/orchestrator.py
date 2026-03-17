"""
orchestrator.py
---------------
The central brain that coordinates all agents in the Job Hunter ecosystem.
"""

from agents.profile_agent import ProfileAgent
from agents.company_agent import CompanyAgent
from agents.scraper_agent import ScraperAgent
from agents.matching_agent import MatchingAgent
from agents.decision_agent import DecisionAgent
from agents.notifier_agent import NotifierAgent
from agents.tailoring_agent import TailoringAgent
from agents.skill_gap_agent import SkillGapAgent
from agents.analytics_agent import AnalyticsAgent
from agents.application_support_agent import ApplicationSupportAgent

class Orchestrator:
    """
    Coordinates the multi-agent workflow.
    """

    def __init__(self, config, db):
        self.config = config
        self.db = db
        self.profile_agent = ProfileAgent(config, db)
        self.company_agent = CompanyAgent(config, db)
        self.scraper_agent = ScraperAgent(config, db)
        self.matching_agent = MatchingAgent(config, db)
        self.decision_agent = DecisionAgent(config, db)
        self.notifier_agent = NotifierAgent(config, db)
        self.tailoring_agent = TailoringAgent(config, db)
        self.skill_gap_agent = SkillGapAgent(config, db)
        self.analytics_agent = AnalyticsAgent(config, db)
        self.app_support_agent = ApplicationSupportAgent(config, db)

    def run_full_scan(self, companies: list):
        """Execute a full intelligence cycle."""
        print(f"[DEBUG] Orchestrator.run_full_scan starting with {len(companies)} companies")
        # 1. Warm up profile
        profile = self.profile_agent.get_profile()
        
        total_found = 0
        total_matches = 0

        for comp in companies:
            # 2. Company Research
            career_url, platform = self.company_agent.research_company(comp.id, comp.name, comp.website)
            if not career_url: continue

            # 3. Scrape
            new_jobs = self.scraper_agent.scrape_jobs(comp.id, comp.name, career_url, comp.website)
            print(f"[DEBUG] Scraping {comp.name} yielded {len(new_jobs)} new jobs")
            total_found += len(new_jobs)

            for job_entry in new_jobs:
                print(f"[DEBUG] Orchestrator loop: processing job {job_entry.get('id')} - {job_entry.get('job').title if job_entry.get('job') else 'N/A'}")
                job_id = job_entry["id"]
                job = job_entry["job"]

                # 4. Match
                print(f"[DEBUG] About to call matching_agent.score_job for {job.title}")
                match_results = self.matching_agent.score_job(job, profile, comp.name)
                if not match_results: continue

                # Persist match data
                import json
                self.db.insert_matched_job(
                    job_id=job_id,
                    score=match_results["final_score"],
                    reason=match_results["reasoning"],
                    scoring_json=json.dumps(match_results)
                )

                # 5. Decide
                action = self.decision_agent.decide(match_results, job_id)

                # 6. Act
                if action == "NOTIFY":
                    # Generate tailored support for top matches
                    tailored_support = self.tailoring_agent.generate_tailored_support(
                        job.title, job.description, profile.summary
                    )
                    
                    # Track as high-priority application candidate
                    self.app_support_agent.record_application(job_id, status="SHORTLISTED")
                    
                    job_data = {
                        "company_name": comp.name,
                        "title": job.title,
                        "location": job.location,
                        "apply_link": job.apply_link,
                        "tailored_summary": tailored_support.get("summary") if tailored_support else None
                    }
                    
                    self.notifier_agent.send_alert(job_data, match_results)
                    self.db.mark_notified([job_id]) 
                    total_matches += 1
                elif action == "WATCHLIST":
                    self.app_support_agent.record_application(job_id, status="WATCHLIST")
                
        # 7. Post-scan intelligence
        gaps = self.skill_gap_agent.analyze_gaps()
        if gaps:
            gap_names = [g["skill"] for g in gaps[:5]]
            self.analytics_agent.log_event("Market Insights", f"Priority skills to learn: {', '.join(gap_names)}")
        
        self.analytics_agent.analyze_trends()
        return total_found, total_matches
