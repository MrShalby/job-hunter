"""
base.py
-------
Base class for all agents in the Job Hunter platform.
"""

import logging
from typing import Any, Optional
from groq import Groq
from database import Database
from config import Config

class BaseAgent:
    """Provides shared functionality for all agents."""

    def __init__(self, config: Config, db: Database):
        self.config = config
        self.db = db
        self.logger = logging.getLogger(f"job_hunter.agents.{self.__class__.__name__}")
        self.client = Groq(api_key=config.groq_api_key)

    def ask_llm(self, prompt: str, system_prompt: str = "You are a helpful assistant.", temperature: float = 0.1) -> str:
        """Utility for simple LLM queries."""
        print(f"[DEBUG] BaseAgent.ask_llm called. Model: {self.config.groq_model or 'llama-3.3-70b-versatile'}")
        print(f"[DEBUG] API Key starts with: {self.config.groq_api_key[:5] if self.config.groq_api_key else 'None'}")
        try:
            print("[DEBUG] Sending request to Groq...")
            response = self.client.chat.completions.create(
                model=self.config.groq_model or "llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                temperature=temperature,
            )
            print("[DEBUG] LLM response received successfully.")
            return response.choices[0].message.content.strip()
        except Exception as exc:
            print(f"[DEBUG] LLM call FAILED with exception: {exc}")
            self.logger.error("LLM call failed: %s", exc)
            return ""

    def log_event(self, event_name: str, details: Any = None):
        """Log significant agent events to console and potentially DB."""
        self.logger.info("[%s] %s: %s", self.__class__.__name__, event_name, details or "")
