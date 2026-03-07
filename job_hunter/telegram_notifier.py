"""
telegram_notifier.py
--------------------
Sends formatted job alert messages to a Telegram chat using the
python-telegram-bot library (async API).

Each message follows a consistent format. Duplicate notifications
are prevented by the 'notified' flag in the matched_jobs table.
"""

import asyncio
import logging
from typing import Optional

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Message templates
# ---------------------------------------------------------------------------

_JOB_MESSAGE_TEMPLATE = """
🚀 *Job Alert*

🏢 *Company:* {company}
💼 *Role:* {title}
📍 *Location:* {location}
⭐ *Match Score:* {score}/10

💡 *Why it's a match:*
_{reason}_

🔗 [Apply Here]({link})
""".strip()

_SUMMARY_MESSAGE_TEMPLATE = """
📊 *Job Hunt Summary*

✅ Matched Jobs Found: *{count}*
🕐 Run completed at: {timestamp}
""".strip()


# ---------------------------------------------------------------------------
# Notifier
# ---------------------------------------------------------------------------

class TelegramNotifier:
    """Sends job alert messages via the Telegram Bot API."""

    def __init__(self, bot_token: str, chat_id: str):
        self._bot = Bot(token=bot_token)
        self._chat_id = chat_id

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send_job_alerts(self, matched_jobs: list) -> list[int]:
        """
        Send a Telegram message for each matched job.

        Args:
            matched_jobs: Rows from matched_jobs JOIN jobs JOIN companies.

        Returns:
            List of matched_job IDs that were successfully notified.
        """
        return asyncio.run(self._send_all(matched_jobs))

    def send_message(self, text: str) -> bool:
        """Send a plain (markdown) message. Returns True on success."""
        return asyncio.run(self._send_text(text))

    # ------------------------------------------------------------------
    # Async implementation
    # ------------------------------------------------------------------

    async def _send_all(self, matched_jobs: list) -> list[int]:
        """Send alerts for all matched jobs concurrently."""
        if not matched_jobs:
            logger.info("No new matched jobs to notify.")
            return []

        notified_ids: list[int] = []

        for job in matched_jobs:
            message = _JOB_MESSAGE_TEMPLATE.format(
                company=self._escape(str(job["company_name"])),
                title=self._escape(str(job["title"])),
                location=self._escape(str(job["location"])),
                score=f"{job['match_score']:.0f}",
                reason=self._escape(str(job["match_reason"] or "High relevance to your profile.")),
                link=str(job["apply_link"]),
            )

            success = await self._send_text(message)
            if success:
                notified_ids.append(job["matched_id"])

        logger.info("Sent %d / %d Telegram alerts.", len(notified_ids), len(matched_jobs))
        return notified_ids

    async def _send_text(self, text: str) -> bool:
        """Send a single Markdown-formatted message to the configured chat."""
        try:
            await self._bot.send_message(
                chat_id=self._chat_id,
                text=text,
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=False,
            )
            return True
        except TelegramError as exc:
            logger.error("Telegram send error: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _escape(text: str) -> str:
        """Escape characters special in Telegram Markdown v1."""
        # Only escape underscore and backtick within regular text
        return text.replace("_", r"\_").replace("`", r"\`").replace("*", r"\*")
