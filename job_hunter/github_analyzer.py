"""
github_analyzer.py
------------------
Analyzes a GitHub user profile using the public GitHub REST API (no auth required
for public repos, but an optional token raises rate limits from 60 → 5000 req/hr).

Extracts:
  - most-used programming languages
  - detected frameworks / topics from repo metadata
  - pinned / popular repository topics
"""

import logging
import os
from collections import Counter
from typing import Optional

import requests

from utils import create_session, retry

logger = logging.getLogger(__name__)

_GITHUB_API = "https://api.github.com"

# Common framework keywords to detect from repo names, descriptions, and topics
_FRAMEWORK_KEYWORDS: set[str] = {
    "react", "vue", "angular", "next", "nuxt", "svelte",
    "django", "flask", "fastapi", "express", "nestjs", "rails",
    "spring", "laravel", "symfony", "gin", "fiber",
    "pytorch", "tensorflow", "keras", "langchain", "llamaindex",
    "docker", "kubernetes", "terraform", "ansible",
    "graphql", "rest", "grpc",
    "postgres", "mysql", "mongodb", "redis", "sqlite",
    "aws", "gcp", "azure",
}


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

from pydantic import BaseModel, Field


class GitHubData(BaseModel):
    """Structured output from GitHub profile analysis."""

    username: str
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    bio: Optional[str] = None
    public_repos: int = 0


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------

class GitHubAnalyzer:
    """Fetches and analyzes a GitHub user's public repositories."""

    def __init__(self, github_token: Optional[str] = None, max_repos: int = 100):
        self._session = create_session()
        self._max_repos = max_repos

        # Optional auth token to raise rate limit
        token = github_token or os.getenv("GITHUB_TOKEN")
        if token:
            self._session.headers["Authorization"] = f"Bearer {token}"
            logger.debug("GitHub API: using authenticated token")
        else:
            logger.debug("GitHub API: unauthenticated (60 req/hr limit)")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, username: str) -> GitHubData:
        """
        Fetch public repos for the given username and return a GitHubData object.

        Args:
            username: GitHub username (case-insensitive).

        Returns:
            Populated GitHubData instance.
        """
        logger.info("Analyzing GitHub profile for '%s'", username)

        user_info = self._fetch_user(username)
        repos = self._fetch_repos(username)

        languages = self._aggregate_languages(repos)
        frameworks, topics = self._detect_frameworks_and_topics(repos)

        result = GitHubData(
            username=username,
            languages=languages,
            frameworks=frameworks,
            topics=topics,
            bio=user_info.get("bio"),
            public_repos=user_info.get("public_repos", 0),
        )
        logger.info(
            "GitHub analysis complete — languages: %s, frameworks: %s",
            languages[:5],
            frameworks[:5],
        )
        return result

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @retry(times=3, delay=2.0, exceptions=(requests.RequestException,))
    def _fetch_user(self, username: str) -> dict:
        """Fetch basic user profile info."""
        resp = self._session.get(f"{_GITHUB_API}/users/{username}")
        resp.raise_for_status()
        return resp.json()

    @retry(times=3, delay=2.0, exceptions=(requests.RequestException,))
    def _fetch_repos(self, username: str) -> list[dict]:
        """Fetch up to max_repos public repositories, sorted by stars."""
        repos: list[dict] = []
        page = 1
        per_page = min(100, self._max_repos)

        while len(repos) < self._max_repos:
            resp = self._session.get(
                f"{_GITHUB_API}/users/{username}/repos",
                params={
                    "sort": "stargazers_count",
                    "direction": "desc",
                    "per_page": per_page,
                    "page": page,
                },
            )
            resp.raise_for_status()
            batch = resp.json()
            if not batch:
                break
            repos.extend(batch)
            page += 1
            if len(batch) < per_page:
                break

        logger.debug("Fetched %d repositories for '%s'", len(repos), username)
        return repos[: self._max_repos]

    def _aggregate_languages(self, repos: list[dict]) -> list[str]:
        """
        Count how many repos use each language.
        Returns languages sorted by frequency (most common first).
        """
        counter: Counter = Counter()
        for repo in repos:
            lang = repo.get("language")
            if lang:
                counter[lang] += 1
        return [lang for lang, _ in counter.most_common(15)]

    def _detect_frameworks_and_topics(
        self, repos: list[dict]
    ) -> tuple[list[str], list[str]]:
        """
        Scan repo names, descriptions, and topics for known framework keywords.

        Returns:
            (frameworks, all_topics)
        """
        found_frameworks: set[str] = set()
        all_topics: Counter = Counter()

        for repo in repos:
            # Collect all topic tags
            for topic in repo.get("topics", []):
                all_topics[topic] += 1
                if topic.lower() in _FRAMEWORK_KEYWORDS:
                    found_frameworks.add(topic.lower())

            # Scan repo name and description for keywords
            text = " ".join(
                filter(None, [repo.get("name", ""), repo.get("description", "")])
            ).lower()
            for keyword in _FRAMEWORK_KEYWORDS:
                if keyword in text:
                    found_frameworks.add(keyword)

        top_topics = [t for t, _ in all_topics.most_common(20)]
        frameworks = sorted(found_frameworks)

        return frameworks, top_topics
