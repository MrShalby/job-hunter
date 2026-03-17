"""
notifier_agent.py
-----------------
Agent responsible for user communication and alerts.
"""

from agents.base import BaseAgent
from telegram_notifier import TelegramNotifier

class NotifierAgent(BaseAgent):
    """
    Handles Slack/Telegram alerts and system notifications.
    """

    def __init__(self, config, db):
        super().__init__(config, db)
        self.notifier = TelegramNotifier(config.telegram_bot_token, config.telegram_chat_id)

    def send_alert(self, job_data: dict, match_results: dict):
        """Sends a high-priority job alert."""
        score = match_results.get("final_score", 0)
        reasoning = match_results.get("reasoning", "")
        tailored = job_data.get("tailored_summary", "")
        
        message = (
            f"🚀 *New High-Match Job Found!*\n\n"
            f"🏢 *Company:* {job_data['company_name']}\n"
            f"🎯 *Role:* {job_data['title']}\n"
            f"📍 *Location:* {job_data['location']}\n"
            f"⭐ *Score:* {score}/10\n\n"
            f"💡 *Why:* {reasoning}\n\n"
            f"✨ *Tailored Pitch:* {tailored}\n\n"
            f"🔗 [View and Apply]({job_data['apply_link']})"
        )
        
        self.notifier._send_message(message)
        self.log_event("Alert Sent", f"{job_data['title']} @ {job_data['company_name']}")

    def send_digest(self, matches: list):
        """Sends a summary digest of multiple matches."""
        if not matches: return
        
        header = f"📊 *Daily Job Intelligence Digest*\nFound {len(matches)} relevant opportunities today:\n\n"
        items = []
        for m in matches:
            items.append(f"• {m['title']} @ {m['company_name']} ({m['score']}/10)")
        
        message = header + "\n".join(items) + "\n\nCheck your dashboard for details!"
        self.notifier._send_message(message)
