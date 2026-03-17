"""
models.py
---------
Centrally defined data models to avoid circular imports and missing module errors.
"""

from typing import List, Optional
from pydantic import BaseModel, Field

class ResumeData(BaseModel):
    """Structured output after processing the resume."""
    skills: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)
    preferred_roles: List[str] = Field(default_factory=list)
    seniority_level: str = Field(default="mid")
    summary: str = Field(default="")

class GitHubData(BaseModel):
    """Structured output from GitHub profile analysis."""
    username: str
    languages: List[str] = Field(default_factory=list)
    frameworks: List[str] = Field(default_factory=list)
    topics: List[str] = Field(default_factory=list)
    bio: Optional[str] = None
    public_repos: int = 0

class UserProfile(BaseModel):
    """Unified user profile used for matching."""
    skills: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)
    roles: List[str] = Field(default_factory=list)
    seniority_level: str = "mid"
    country: str = "Canada"
    summary: str = ""

    def to_prompt_text(self) -> str:
        """Format profile for LLM prompt."""
        return f"Skills: {', '.join(self.skills)}\nRoles: {', '.join(self.roles)}\nSeniority: {self.seniority_level}\nSummary: {self.summary}"

class Company(BaseModel):
    """Lightweight company record used within the pipeline."""
    id: int = -1
    name: str
    website: str
    country: str
    career_url: Optional[str] = None

class JobListing(BaseModel):
    """A single job posting extracted from a career page."""
    title: str
    location: str = "Not specified"
    description: str = ""
    apply_link: str = ""
    company_name: str = ""
