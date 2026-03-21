"""
job_hunter.agents.profile_agent
--------------------------------
ProfileAnalysisAgent — builds a comprehensive user profile by combining
resume data, GitHub activity, and LLM-powered synthesis.

Pipeline:
    1. Parse PDF resume with pdfplumber → structured text
    2. Fetch GitHub repos, languages, topics via GitHub REST API
    3. Send both to Groq LLM for unified profile synthesis
    4. Return a rich profile dict (skills, experience, goals, etc.)
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import aiohttp

from job_hunter.agents.base import AgentResult, BaseAgent

logger = logging.getLogger(__name__)


class ProfileAnalysisAgent(BaseAgent):
    """
    Analyzes the user's resume and GitHub profile to produce a
    comprehensive, structured professional profile.

    Features:
        - PDF resume parsing (via pdfplumber)
        - GitHub REST API integration (repos, languages, topics, stars)
        - LLM-powered skill extraction and career analysis (Groq)
        - Unified profile synthesis merging all data sources

    Args:
        groq_api_key:   API key for Groq inference.
        resume_path:    Local path to the PDF resume (optional).
        github_token:   GitHub personal access token (optional, for rate limits).
        model:          Groq model to use (default ``mixtral-8x7b-32768``).
        timeout:        Max seconds for the agent to run.
        retries:        Number of retry attempts.
    """

    def __init__(
        self,
        groq_api_key: str,
        resume_path: Optional[str] = None,
        github_token: Optional[str] = None,
        model: str = "mixtral-8x7b-32768",
        timeout: Optional[float] = 120.0,
        retries: int = 2,
    ) -> None:
        super().__init__(name="ProfileAnalysis", timeout=timeout, retries=retries)
        self._groq_api_key = groq_api_key
        self._resume_path = resume_path
        self._github_token = github_token
        self._model = model

    # ------------------------------------------------------------------
    # Main execution
    # ------------------------------------------------------------------

    async def execute(self, context: Dict[str, Any]) -> AgentResult:
        """
        Build a user profile from resume and GitHub data.

        Context keys consumed:
            - ``github_username`` (str): GitHub handle to analyze.
            - ``resume_path`` (str, optional): overrides constructor path.

        Context keys produced (on success):
            A rich profile dict with keys: ``core_skills``,
            ``technology_stack``, ``experience_level``, ``specializations``,
            ``career_goals``, ``strengths``, ``resume_data``, ``github_data``.

        Returns:
            AgentResult with the synthesized profile as ``data``.
        """
        logger.info("Starting profile analysis …")

        # 1. Parse resume
        resume_path = context.get("resume_path", self._resume_path)
        resume_data: Dict[str, Any] = {}
        if resume_path:
            resume_data = await self._analyze_resume(resume_path)
            logger.info("Resume parsed: %d skill categories found.",
                        len(resume_data.get("skills", {})))
        else:
            logger.warning("No resume path provided — skipping resume analysis.")

        # 2. Fetch GitHub data
        github_username = context.get("github_username")
        github_data: Dict[str, Any] = {}
        if github_username:
            github_data = await self._analyze_github(github_username)
            logger.info(
                "GitHub analyzed: %d languages, %d topics.",
                len(github_data.get("languages", {})),
                len(github_data.get("topics", [])),
            )
        else:
            logger.warning("No GitHub username — skipping GitHub analysis.")

        # 3. LLM synthesis
        if resume_data or github_data:
            profile = await self._synthesize_profile(resume_data, github_data)
        else:
            logger.error("No data sources available for profile synthesis.")
            return self.failure("Neither resume nor GitHub data available.")

        # 4. Attach raw sources for downstream agents
        profile["resume_data"] = resume_data
        profile["github_data"] = github_data

        logger.info("Profile synthesis complete.")
        return self.success(profile)

    # ------------------------------------------------------------------
    # Resume analysis
    # ------------------------------------------------------------------

    async def _analyze_resume(self, resume_path: str) -> Dict[str, Any]:
        """
        Extract structured data from a PDF resume using pdfplumber
        and Groq LLM.

        Args:
            resume_path: Local filesystem path to the PDF.

        Returns:
            Dict with keys: skills, experience, education,
            certifications, career_level, preferred_roles, locations.
        """
        try:
            import pdfplumber
        except ImportError:
            logger.error("pdfplumber not installed — cannot parse resume PDF.")
            return {}

        try:
            text = ""
            with pdfplumber.open(resume_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"

            if not text.strip():
                logger.warning("Resume PDF is empty or could not be read.")
                return {}

            logger.debug("Extracted %d chars from resume.", len(text))
            return await self._llm_extract_resume(text)

        except FileNotFoundError:
            logger.error("Resume file not found: '%s'", resume_path)
            return {}
        except Exception as exc:
            logger.error("Resume parsing failed: %s", exc)
            return {}

    async def _llm_extract_resume(self, text: str) -> Dict[str, Any]:
        """Send resume text to the LLM for structured extraction."""
        prompt = f"""Analyze this resume and extract structured information.

Resume:
{text[:8000]}

Extract and return ONLY valid JSON:
{{
  "skills": {{
    "technical": ["Python", "AWS"],
    "soft": ["Leadership", "Communication"],
    "languages": ["English"],
    "frameworks": ["React", "Django"]
  }},
  "experience": [
    {{
      "role": "Senior Engineer",
      "company": "Acme Corp",
      "duration_months": 24,
      "achievements": ["Led team of 5"]
    }}
  ],
  "education": [
    {{
      "degree": "B.S. Computer Science",
      "institution": "MIT",
      "year": 2018
    }}
  ],
  "certifications": [],
  "career_level": "senior",
  "preferred_roles": ["Staff Engineer", "Tech Lead"],
  "locations": ["San Francisco", "Remote"],
  "total_experience_years": 5
}}"""

        return await self._groq_json_request(prompt)

    # ------------------------------------------------------------------
    # GitHub analysis
    # ------------------------------------------------------------------

    async def _analyze_github(self, username: str) -> Dict[str, Any]:
        """
        Fetch and analyze a GitHub profile via the REST API.

        Returns:
            Dict with keys: languages, topics, top_repos, total_stars,
            public_repos, followers, bio.
        """
        headers: Dict[str, str] = {"Accept": "application/vnd.github.v3+json"}
        if self._github_token:
            headers["Authorization"] = f"token {self._github_token}"

        try:
            async with aiohttp.ClientSession(headers=headers) as session:
                # User profile
                async with session.get(
                    f"https://api.github.com/users/{username}", timeout=aiohttp.ClientTimeout(total=15)
                ) as resp:
                    if resp.status != 200:
                        logger.warning("GitHub user API returned %d", resp.status)
                        return {}
                    user_data = await resp.json()

                # Repositories (most recently updated)
                async with session.get(
                    f"https://api.github.com/users/{username}/repos",
                    params={"sort": "updated", "per_page": "30", "type": "owner"},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    if resp.status != 200:
                        logger.warning("GitHub repos API returned %d", resp.status)
                        return {}
                    repos: List[Dict[str, Any]] = await resp.json()

        except aiohttp.ClientError as exc:
            logger.error("GitHub API request failed: %s", exc)
            return {}

        # Aggregate language usage
        languages: Dict[str, int] = {}
        topics: set[str] = set()

        for repo in repos:
            lang = repo.get("language")
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
            topics.update(repo.get("topics", []))

        # Sort languages by frequency
        sorted_langs = dict(sorted(languages.items(), key=lambda x: x[1], reverse=True))

        return {
            "bio": user_data.get("bio", ""),
            "public_repos": user_data.get("public_repos", 0),
            "followers": user_data.get("followers", 0),
            "languages": sorted_langs,
            "topics": sorted(topics),
            "top_repos": [
                {
                    "name": r["name"],
                    "description": r.get("description", ""),
                    "language": r.get("language"),
                    "stars": r.get("stargazers_count", 0),
                    "url": r.get("html_url", ""),
                }
                for r in sorted(repos, key=lambda r: r.get("stargazers_count", 0), reverse=True)[:5]
            ],
            "total_stars": sum(r.get("stargazers_count", 0) for r in repos),
        }

    # ------------------------------------------------------------------
    # LLM-powered profile synthesis
    # ------------------------------------------------------------------

    async def _synthesize_profile(
        self, resume: Dict[str, Any], github: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Merge resume and GitHub data into a unified professional profile."""
        prompt = f"""Create a unified professional profile from the following data sources.

Resume Data:
{json.dumps(resume, indent=2, default=str)[:4000]}

GitHub Data:
{json.dumps(github, indent=2, default=str)[:4000]}

Return ONLY valid JSON with:
{{
  "core_skills": ["Python", "AWS"],
  "technology_stack": {{
    "primary": ["Python", "React"],
    "secondary": ["Docker", "PostgreSQL"]
  }},
  "experience_level": "senior",
  "total_experience_years": 5,
  "specializations": ["Backend Development", "System Design"],
  "career_goals": ["Staff Engineer", "Tech Lead"],
  "strengths": ["Strong Python expertise", "Cloud architecture"],
  "learning_interests": ["Kubernetes", "Machine Learning"],
  "summary": "Senior backend engineer with 5 years experience..."
}}"""

        return await self._groq_json_request(prompt)

    # ------------------------------------------------------------------
    # Groq LLM helper
    # ------------------------------------------------------------------

    async def _groq_json_request(self, prompt: str) -> Dict[str, Any]:
        """
        Send a prompt to Groq and parse the JSON response.

        Uses the REST API directly (avoids groq SDK import issues).
        """
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._groq_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url, headers=headers, json=payload,
                    timeout=aiohttp.ClientTimeout(total=60),
                ) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        logger.error("Groq API error %d: %s", resp.status, body[:500])
                        return {}

                    data = await resp.json()
                    content = data["choices"][0]["message"]["content"]
                    return json.loads(content)

        except json.JSONDecodeError as exc:
            logger.error("Failed to parse Groq JSON response: %s", exc)
            return {}
        except aiohttp.ClientError as exc:
            logger.error("Groq API request failed: %s", exc)
            return {}
        except Exception as exc:
            logger.error("Unexpected error in Groq request: %s", exc)
            return {}
