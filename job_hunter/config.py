"""
config.py
---------
Centralized configuration loader for the AI Job Hunting Agent.
All settings are loaded from environment variables (via .env file).
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Project root = parent of the job_hunter/ package directory
PROJECT_ROOT = Path(__file__).parent.parent.resolve()

# Load .env file from the project root
env_path = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=env_path)


class Config(BaseModel):
    """Strongly-typed configuration object validated by Pydantic."""

    # --- API Keys ---
    groq_api_key: str = Field(..., description="Groq API key for LLM inference")
    telegram_bot_token: str = Field(..., description="Telegram Bot token")
    telegram_chat_id: str = Field(..., description="Telegram chat ID to send alerts to")
    groq_model: str = Field(
        default="llama-3.3-70b-versatile", description="Groq model ID to use"
    )

    # --- User Settings ---
    country: str = Field(default="Canada", description="Target country to filter jobs")
    github_username: str = Field(..., description="GitHub username for profile analysis")
    resume_path: str = Field(
        default="resume.pdf", description="Path to the user's PDF resume"
    )

    # --- Agent Settings ---
    match_score_threshold: int = Field(
        default=7,
        ge=1,
        le=10,
        description="Minimum LLM match score (1-10) to send a Telegram alert",
    )
    scheduler_interval_hours: float = Field(
        default=6, description="How often (hours) to run the full pipeline"
    )
    max_companies_per_run: int = Field(
        default=50, description="Max companies to scan per run to avoid rate limits"
    )
    request_timeout: int = Field(
        default=15, description="HTTP request timeout in seconds"
    )
    playwright_timeout: int = Field(
        default=30000, description="Playwright page load timeout in ms"
    )

    # --- Database ---
    db_path: str = Field(default="job_hunter.db", description="SQLite database file path")
    dashboard_port: int = Field(default=5000, description="Port for the Flask dashboard")

    # --- Paths ---
    companies_csv: str = Field(
        default="companies.csv", description="CSV file with company data"
    )

    class Config:
        extra = "ignore"


def load_config() -> Config:
    """
    Load and validate configuration from environment variables.
    Raises a clear error if required variables are missing.
    """
    try:
        cfg = Config(
            groq_api_key=os.environ["GROQ_API_KEY"],
            telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
            telegram_chat_id=os.environ["TELEGRAM_CHAT_ID"],
            country=os.getenv("COUNTRY", "Canada"),
            github_username=os.environ["GITHUB_USERNAME"],
            resume_path=os.getenv("RESUME_PATH", str(PROJECT_ROOT / "resume.pdf")),
            groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            match_score_threshold=int(os.getenv("MATCH_SCORE_THRESHOLD", "7")),
            scheduler_interval_hours=float(os.getenv("SCHEDULER_INTERVAL_HOURS", "6")),
            max_companies_per_run=int(os.getenv("MAX_COMPANIES_PER_RUN", "50")),
            db_path=os.getenv("DB_PATH", str(PROJECT_ROOT / "job_hunter.db")),
            companies_csv=os.getenv("COMPANIES_CSV", str(PROJECT_ROOT / "companies.csv")),
            dashboard_port=int(os.getenv("DASHBOARD_PORT", "5000")),
        )
        return cfg
    except KeyError as e:
        raise EnvironmentError(
            f"Missing required environment variable: {e}. "
            "Please copy .env.example to .env and fill in all values."
        ) from e
