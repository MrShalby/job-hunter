"""
application_support_agent.py
----------------------------
Agent for helping track and support the job application lifecycle.
"""

from agents.base import BaseAgent
from datetime import datetime

class ApplicationSupportAgent(BaseAgent):
    """
    Manages job states, notes, and application history.
    """

    def record_application(self, job_id: int, status: str = "SHORTLISTED", notes: str = None):
        """Update the status of an application."""
        self.db.update_application_status(
            job_id=job_id,
            status=status,
            notes=notes,
            applied_at=datetime.utcnow().isoformat() if status == "APPLIED" else None
        )
        self.log_event("Application Updated", f"Job {job_id} -> {status}")

    def get_application_history(self, job_id: int):
        """Fetch history for a specific job."""
        with self.db._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM interaction_history WHERE job_id = ? ORDER BY created_at DESC",
                (job_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def add_interview_note(self, job_id: int, note_text: str):
        """Append notes to an ongoing application."""
        current = self.db.update_application_status(
            job_id=job_id,
            status="INTERVIEW",
            notes=f"\n[Interview {datetime.utcnow().date()}] {note_text}"
        )
