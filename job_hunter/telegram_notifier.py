"""
telegram_notifier.py
--------------------
Simple wrapper for sending Telegram alerts via the Bot API.
"""

import logging
import requests
from typing import Optional

logger = logging.getLogger(__name__)

class TelegramNotifier:
    """Sends messages to a specific Telegram chat via a bot."""

    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{token}"

    def _send_message(self, text: str, parse_mode: str = "Markdown") -> bool:
        """Sends a text message using the Telegram API."""
        if not self.token or not self.chat_id:
            logger.warning("Telegram configuration missing. Skipping alert.")
            return False

        url = f"{self.base_url}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": False
        }

        try:
            response = requests.post(url, json=payload, timeout=10)
            response.raise_for_status()
            return True
        except Exception as exc:
            logger.error("Failed to send Telegram message: %s", exc)
            return False
