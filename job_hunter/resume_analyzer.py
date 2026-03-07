"""
resume_analyzer.py
------------------
Extracts text from a PDF resume using pdfplumber, then uses the Groq LLM
to parse structured skill/role information from it.
"""

import json
import logging
from pathlib import Path
from typing import Optional

import pdfplumber
from groq import Groq
from pydantic import BaseModel, Field

from utils import clean_text, truncate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class ResumeData(BaseModel):
    """Structured output after processing the resume."""

    skills: list[str] = Field(default_factory=list, description="Technical skills")
    technologies: list[str] = Field(default_factory=list, description="Tools / frameworks")
    preferred_roles: list[str] = Field(default_factory=list, description="Job titles user targets")
    seniority_level: str = Field(default="mid", description="junior | mid | senior | lead")
    summary: str = Field(default="", description="Short professional summary")

    def merge(self, other: "ResumeData") -> "ResumeData":
        """Merge two ResumeData objects (useful for multi-page resumes)."""
        return ResumeData(
            skills=list(set(self.skills + other.skills)),
            technologies=list(set(self.technologies + other.technologies)),
            preferred_roles=list(set(self.preferred_roles + other.preferred_roles)),
            seniority_level=self.seniority_level or other.seniority_level,
            summary=self.summary or other.summary,
        )


# ---------------------------------------------------------------------------
# Resume Analyzer
# ---------------------------------------------------------------------------

_EXTRACT_PROMPT = """You are a professional resume parser. 
Extract structured information from the resume text below.

Return ONLY valid JSON matching this schema (no markdown, no commentary):
{{
  "skills": ["list of technical skills, e.g. Python, SQL, React"],
  "technologies": ["frameworks, tools, and platforms, e.g. FastAPI, Docker, AWS"],
  "preferred_roles": ["job titles the candidate targets or previously held, e.g. Backend Engineer"],
  "seniority_level": "one of: junior | mid | senior | lead",
  "summary": "one sentence professional summary"
}}

Resume text:
---
{text}
---"""


class ResumeAnalyzer:
    """Parses a PDF resume and extracts structured profile data via Groq."""

    def __init__(self, groq_api_key: str, model: str = "llama-3.3-70b-versatile"):
        self._client = Groq(api_key=groq_api_key)
        self._model = model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, resume_path: str) -> ResumeData:
        """
        Full pipeline: read PDF → extract text → LLM parse → return ResumeData.

        Args:
            resume_path: Absolute or relative path to the PDF file.

        Returns:
            Populated ResumeData instance.
        """
        path = Path(resume_path)
        if not path.exists():
            raise FileNotFoundError(f"Resume not found at '{resume_path}'")

        logger.info("Reading resume from '%s'", path)
        text = self._extract_text(path)

        if not text.strip():
            raise ValueError("Could not extract any text from the resume PDF.")

        logger.info("Extracted %d characters from resume. Sending to LLM…", len(text))
        return self._parse_with_llm(text)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _extract_text(self, path: Path) -> str:
        """Use pdfplumber to extract all text from the PDF."""
        pages_text: list[str] = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                raw = page.extract_text()
                if raw:
                    pages_text.append(clean_text(raw))
        return "\n\n".join(pages_text)

    def _parse_with_llm(self, text: str) -> ResumeData:
        """Send resume text to Groq and parse the JSON response."""
        prompt = _EXTRACT_PROMPT.format(text=truncate(text, max_chars=6000))

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=1024,
            )
            raw_json = response.choices[0].message.content.strip()

            # Strip markdown fences if present
            if raw_json.startswith("```"):
                raw_json = raw_json.split("```")[1]
                if raw_json.startswith("json"):
                    raw_json = raw_json[4:]

            data = json.loads(raw_json)
            result = ResumeData(**data)
            logger.info(
                "Resume parsed — skills: %d, roles: %d, seniority: %s",
                len(result.skills),
                len(result.preferred_roles),
                result.seniority_level,
            )
            return result

        except (json.JSONDecodeError, KeyError) as exc:
            logger.error("Failed to parse LLM response as JSON: %s", exc)
            # Return a best-effort empty result rather than crashing
            return ResumeData()
        except Exception as exc:
            logger.error("Groq API error during resume analysis: %s", exc)
            raise
