"""
profile_builder.py
------------------
Combines resume data, GitHub analysis, and optional user preferences
into a single unified UserProfile used by the job matching engine.
"""

import logging
from typing import Optional

from pydantic import BaseModel, Field

from resume_analyzer import ResumeData
from github_analyzer import GitHubData

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class UserProfile(BaseModel):
    """
    Unified user profile sent to the job matcher.

    All list fields are deduplicated and lowercased for consistent LLM prompting.
    """

    skills: list[str] = Field(
        default_factory=list,
        description="All technical skills merged from resume + GitHub",
    )
    technologies: list[str] = Field(
        default_factory=list,
        description="Frameworks, tools, and platforms",
    )
    roles: list[str] = Field(
        default_factory=list,
        description="Target job titles / preferred roles",
    )
    seniority_level: str = Field(default="mid", description="junior | mid | senior | lead")
    country: str = Field(default="", description="Target country for job search")
    summary: str = Field(default="", description="Short professional summary")

    def to_prompt_text(self) -> str:
        """
        Render the profile as a concise text block suitable for LLM prompts.
        """
        lines = [
            f"Seniority: {self.seniority_level}",
            f"Target country: {self.country}",
            f"Target roles: {', '.join(self.roles) or 'Not specified'}",
            f"Skills: {', '.join(self.skills) or 'Not specified'}",
            f"Technologies: {', '.join(self.technologies) or 'Not specified'}",
        ]
        if self.summary:
            lines.insert(0, f"Summary: {self.summary}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------

class ProfileBuilder:
    """Merges multiple data sources into a single UserProfile."""

    def build(
        self,
        resume_data: ResumeData,
        github_data: GitHubData,
        country: str,
        extra_skills: Optional[list[str]] = None,
        extra_roles: Optional[list[str]] = None,
    ) -> UserProfile:
        """
        Build a UserProfile from resume + GitHub data.

        Args:
            resume_data:  Output from ResumeAnalyzer.
            github_data:  Output from GitHubAnalyzer.
            country:      Target country for job search (from config).
            extra_skills: Optional manually added skills.
            extra_roles:  Optional manually specified preferred roles.

        Returns:
            Unified UserProfile.
        """
        # Merge and deduplicate skills
        all_skills = self._merge_lists(
            resume_data.skills,
            resume_data.technologies,
            github_data.languages,
            github_data.frameworks,
            extra_skills or [],
        )

        # Merge technologies (keep them separate from raw skills for richer prompts)
        all_technologies = self._merge_lists(
            resume_data.technologies,
            github_data.frameworks,
            github_data.topics[:10],  # Top 10 repo topics as signals
        )

        # Merge role preferences
        all_roles = self._merge_lists(
            resume_data.preferred_roles,
            extra_roles or [],
        )

        profile = UserProfile(
            skills=all_skills,
            technologies=all_technologies,
            roles=all_roles,
            seniority_level=resume_data.seniority_level,
            country=country,
            summary=resume_data.summary,
        )

        logger.info(
            "Profile built | skills: %d | technologies: %d | roles: %d | country: %s",
            len(profile.skills),
            len(profile.technologies),
            len(profile.roles),
            profile.country,
        )
        return profile

    # ------------------------------------------------------------------

    @staticmethod
    def _merge_lists(*lists: list[str]) -> list[str]:
        """
        Deduplicate and normalise multiple string lists.
        Preserves insertion order while removing case-insensitive duplicates.
        """
        seen: set[str] = set()
        result: list[str] = []
        for lst in lists:
            for item in lst:
                normalized = item.strip().lower()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    result.append(normalized)
        return result
