"""
matching_agent.py
-----------------
Agent responsible for deep multi-factor job matching and explainability.
"""

import json
from typing import List, Optional
from agents.base import BaseAgent
from job_scraper import JobListing
from models import UserProfile

class MatchingAgent(BaseAgent):
    """
    Performs multi-factor ranking and generates structured match explanations.
    """

    def __init__(self, config, db):
        super().__init__(config, db)
        self.threshold = config.match_score_threshold

    def score_job(self, job: JobListing, profile: UserProfile, company_context: str = ""):
        """
        Deep multi-factor scoring using LLM.
        """
        print(f"[DEBUG] MatchingAgent.score_job entry for job: {job.title} at {company_context}")
        prompt = self._build_matching_prompt(job, profile, company_context)
        
        system_prompt = (
            "You are a senior technical recruiter. Evaluate the fit between the candidate and the job. "
            "Perform job matching analysis with the following weights: "
            "1. Tech Stack & Skills: 40% | 2. Experience & Seniority: 30% | 3. Role Title Fit: 30% "
            "HARD FILTERS: "
            "- If the job location contradicts user location preferences (and is not remote), penalize heavily. "
            "- If a mandatory skill is missing, cap the score at 6/10. "
            "Respond ONLY with a JSON object."
        )
        
        raw_response = self.ask_llm(prompt, system_prompt=system_prompt)
        
        try:
            # Clean possible markdown fences
            if raw_response.startswith("```"):
                raw_response = raw_response.split("```")[1]
                if raw_response.startswith("json"): raw_response = raw_response[4:]
            
            data = json.loads(raw_response.strip())
            return data
            
        except Exception as exc:
            self.logger.error("Failed to parse matching response: %s | Raw: %s", exc, raw_response)
            return None

    def _build_matching_prompt(self, job: JobListing, profile: UserProfile, context: str) -> str:
        """Construct the rich multi-factor prompt."""
        return f"""
EVALUATE JOB FIT FOR:
---
CANDIDATE:
{profile.to_prompt_text()}
---
JOB:
Title: {job.title}
Company: {context}
Location: {job.location}
Description: {job.description[:2000]}
---
Return a JSON object with this exact structure:
{{
  "factors": {{
    "skills_match": <score 0-10>,
    "experience_fit": <score 0-10>,
    "seniority_fit": <score 0-10>,
    "stack_fit": <score 0-10>,
    "location_fit": <score 0-10>
  }},
  "final_score": <weighted average 1-10>,
  "reasoning": "<concise explanation of the score>",
  "strengths": ["list of 2-3 top matching attributes"],
  "weaknesses": ["list of 1-2 missing or weak attributes"],
  "skill_gaps": ["specific skills requested but missing from profile"]
}}
"""
