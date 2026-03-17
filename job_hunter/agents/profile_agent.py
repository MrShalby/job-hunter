"""
profile_agent.py
----------------
Agent responsible for building and continuously improving the user profile.
It merges resume data, GitHub data, and behavioral memory.
"""

import json
import logging
from typing import Optional, List
from pydantic import BaseModel, Field

from agents.base import BaseAgent
from resume_analyzer import ResumeAnalyzer
from github_analyzer import GitHubAnalyzer
from models import UserProfile, ResumeData, GitHubData

class ProfileAgent(BaseAgent):
    """
    Manages the user's professional identity.
    Learns from interaction history to adapt preferences over time.
    """

    def __init__(self, config, db):
        super().__init__(config, db)
        self.resume_analyzer = ResumeAnalyzer(groq_api_key=config.groq_api_key)
        self.github_analyzer = GitHubAnalyzer()

    def get_profile(self) -> UserProfile:
        """
        Builds the unified profile by analyzing sources and enriching with memory.
        """
        # 1. Load basic profile from resume if possible
        resume_data = ResumeData()
        try:
            resume_data = self.resume_analyzer.analyze(self.config.resume_path)
        except Exception as exc:
            self.logger.warning("Resume analysis failed: %s", exc)

        # 2. Load GitHub data
        github_data = GitHubData(username=self.config.github_username)
        try:
            github_data = self.github_analyzer.analyze(self.config.github_username)
        except Exception as exc:
            self.logger.warning("GitHub analysis failed: %s", exc)

        # 3. Incorporate behavioral memory from DB
        memory_preferences = self._get_memory_preferences()
        
        # 4. Merge everything using existing logic (reusing ProfileBuilder-like logic)
        profile = self._build_unified_profile(resume_data, github_data, memory_preferences)
        
        return profile

    def _get_memory_preferences(self) -> dict:
        """Fetch learned preferences from the database."""
        prefs = {
            "disliked_roles": json.loads(self.db.get_preference("disliked_roles", "[]")),
            "preferred_tech": json.loads(self.db.get_preference("preferred_tech", "[]")),
            "locations": json.loads(self.db.get_preference("locations", "[]")),
            "remote": self.db.get_preference("remote_preference", "flexible")
        }
        return prefs

    def _build_unified_profile(self, resume: ResumeData, github: GitHubData, memory: dict) -> UserProfile:
        """Unified merge logic with memory injection."""
        # This simplifies the old ProfileBuilder and adds memory injection
        all_skills = list(set(resume.skills + resume.technologies + github.languages + github.frameworks + memory["preferred_tech"]))
        
        # Deduplicate and clean
        all_skills = [s.strip().lower() for s in all_skills if s.strip()]
        
        profile = UserProfile(
            skills=all_skills,
            technologies=resume.technologies + github.frameworks,
            roles=resume.preferred_roles,
            seniority_level=resume.seniority_level,
            country=self.config.country,
            summary=resume.summary
        )
        
        # Filter profile based on memory (e.g., remove disliked roles if we wanted to be aggressive)
        return profile

    def update_from_interaction(self, job_id: int, interaction_type: str):
        """Update user preferences based on how they interact with jobs."""
        self.db.log_interaction(job_id, interaction_type)
        self.logger.info("Interaction logged: %d -> %s", job_id, interaction_type)
        
        # Logic to 'learn': if multiple jobs with "blockchain" are ignored, maybe add "blockchain" to disliked_tech
        # (Simplified for now, can be expanded with analytics agent)
