"""
job_matcher.py
--------------
Uses the Groq LLM to score how well a job listing matches the user's profile.

The LLM returns a JSON object: {"score": 1-10, "reason": "..."}
Only jobs scoring >= threshold (default 7) are kept.
"""

import json
import logging
import time
from typing import Optional

from groq import Groq
from pydantic import BaseModel, Field

from job_scraper import JobListing
from profile_builder import UserProfile
from utils import truncate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class MatchResult(BaseModel):
    """Output of the LLM job matching step."""

    score: float = Field(ge=0, le=10)
    reason: str = ""
    job: JobListing
    company_name: str = ""


# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------

_MATCH_PROMPT = """You are an expert technical recruiter evaluating job-candidate fit.

Candidate Profile:
{profile}

Job Listing:
Company: {company}
Title: {title}
Location: {location}
Description:
{description}

Rate the match between this candidate and this job on a scale of 1 to 10.
Consider: required skills, seniority, role alignment, and location fit.

Respond ONLY with valid JSON (no markdown, no explanation outside the JSON):
{{
  "score": <integer 1-10>,
  "reason": "<one or two sentence explanation>"
}}"""


# ---------------------------------------------------------------------------
# Matcher
# ---------------------------------------------------------------------------

class JobMatcher:
    """LLM-powered job-candidate match scorer."""

    def __init__(
        self,
        groq_api_key: str,
        threshold: int = 7,
        model: str = "llama-3.3-70b-versatile",
        rate_limit_delay: float = 0.5,
    ):
        self._client = Groq(api_key=groq_api_key)
        self._threshold = threshold
        self._model = model
        self._delay = rate_limit_delay  # seconds between API calls

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def filter_matches(
        self,
        jobs: list[JobListing],
        profile: UserProfile,
        company_name: str = "",
    ) -> list[MatchResult]:
        """
        Score all jobs and return those that meet the threshold.

        Args:
            jobs:         List of scraped JobListing objects.
            profile:      User profile to match against.
            company_name: Company name for context in the prompt.

        Returns:
            List of MatchResult objects with score >= threshold.
        """
        matches: list[MatchResult] = []

        for job in jobs:
            result = self._score_job(job, profile, company_name)
            if result and result.score >= self._threshold:
                matches.append(result)
                logger.info(
                    "[MATCH] %s @ %s | score=%.0f | %s",
                    job.title, company_name, result.score, result.reason[:80],
                )
            else:
                score_str = f"{result.score:.0f}" if result else "err"
                logger.debug(
                    "[no match] %s @ %s | score=%s",
                    job.title, company_name, score_str,
                )

            # Respect rate limits
            time.sleep(self._delay)

        return matches

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _score_job(
        self, job: JobListing, profile: UserProfile, company_name: str
    ) -> Optional[MatchResult]:
        """Call the LLM and parse the score/reason JSON."""
        prompt = _MATCH_PROMPT.format(
            profile=profile.to_prompt_text(),
            company=company_name or "Unknown",
            title=job.title,
            location=job.location,
            description=truncate(job.description, 1500),
        )

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=256,
            )
            raw = response.choices[0].message.content.strip()

            # Strip markdown fences
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]

            data = json.loads(raw)
            return MatchResult(
                score=float(data["score"]),
                reason=data.get("reason", ""),
                job=job,
                company_name=company_name,
            )

        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            logger.warning("Failed to parse match response for '%s': %s", job.title, exc)
            return None
        except Exception as exc:
            logger.error("Groq API error matching '%s': %s", job.title, exc)
            return None
