"""
utils.py
--------
Shared utilities: logging setup, safe HTTP helpers, text normalization,
and retry decorators used across all modules.
"""

import logging
import time
import re
import functools
from typing import Callable, TypeVar, Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def setup_logging(level: int = logging.INFO) -> None:
    """Configure root logger with a consistent format (both console and file)."""
    from pathlib import Path
    import sys
    import os
    
    # Create logs directory in parent of job_hunter module
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
    # Create fixed name for the current session log and a symlink if possible, or just timestamped
    from datetime import datetime
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    log_filename = log_dir / f"system_{timestamp}.log"
    latest_log = log_dir / "latest.log"
    
    # Root logger config
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    
    # Clear any existing handlers to avoid duplicates
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Pro-level format: [Timestamp] [LEVEL] [PID:TID] [Logger] Message
    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)-7s] [PID:%(process)d] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # File handler
    file_handler = logging.FileHandler(log_filename, encoding='utf-8')
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
    
    # Also log to latest.log (overwriting each run)
    latest_handler = logging.FileHandler(latest_log, mode='w', encoding='utf-8')
    latest_handler.setFormatter(formatter)
    root_logger.addHandler(latest_handler)
    
    # Silence noisy dependencies
    for noisy in ("httpx", "httpcore", "urllib3", "charset_normalizer", "playwright"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.info("Logging initialized. Session log: %s", log_filename)


# ---------------------------------------------------------------------------
# HTTP Session with retries
# ---------------------------------------------------------------------------

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def create_session(
    retries: int = 3,
    backoff_factor: float = 0.5,
    timeout: int = 15,
) -> requests.Session:
    """
    Create a requests.Session with automatic retry logic for transient errors.

    Retries on: 429, 500, 502, 503, 504.
    """
    session = requests.Session()
    session.headers.update(_DEFAULT_HEADERS)

    retry = Retry(
        total=retries,
        read=retries,
        connect=retries,
        backoff_factor=backoff_factor,
        status_forcelist={429, 500, 502, 503, 504},
        allowed_methods={"GET", "HEAD"},
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    # Attach timeout as a default
    session.request = functools.partial(session.request, timeout=timeout)  # type: ignore[method-assign]
    return session


# ---------------------------------------------------------------------------
# Retry decorator (for any function)
# ---------------------------------------------------------------------------

F = TypeVar("F", bound=Callable[..., Any])


def retry(times: int = 3, delay: float = 2.0, exceptions: tuple = (Exception,)):
    """
    Decorator to retry a function on failure.

    Args:
        times:      Maximum attempts.
        delay:      Seconds to wait between attempts.
        exceptions: Tuple of exception types to catch and retry on.
    """
    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            logger = logging.getLogger(fn.__module__)
            last_exc: Exception | None = None
            for attempt in range(1, times + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    logger.warning(
                        "Attempt %d/%d for '%s' failed: %s",
                        attempt, times, fn.__name__, exc,
                    )
                    if attempt < times:
                        time.sleep(delay)
            raise RuntimeError(
                f"'{fn.__name__}' failed after {times} attempts."
            ) from last_exc
        return wrapper  # type: ignore[return-value]
    return decorator


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    """Collapse whitespace and strip leading/trailing spaces."""
    return re.sub(r"\s+", " ", text).strip()


def truncate(text: str, max_chars: int = 4000) -> str:
    """Truncate text to max_chars, appending '…' if truncated."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


def normalize_url(url: str) -> str:
    """Ensure URL has a scheme and no trailing slash."""
    url = url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def is_valid_url(url: str) -> bool:
    """Basic URL validation."""
    pattern = re.compile(
        r"^https?://"               # scheme
        r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}"  # domain
        r"(?::\d+)?(?:/[^\s]*)?$"   # optional port + path
    )
    return bool(pattern.match(url))


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

def chunk_list(lst: list, size: int) -> list[list]:
    """Split a list into chunks of 'size'."""
    return [lst[i : i + size] for i in range(0, len(lst), size)]
