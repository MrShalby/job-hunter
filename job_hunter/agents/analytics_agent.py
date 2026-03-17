"""
analytics_agent.py
------------------
Agent for computing and persisting system-wide analytics and performance metrics.
"""

from agents.base import BaseAgent
from datetime import datetime, timedelta

class AnalyticsAgent(BaseAgent):
    """
    Tracks and records metrics for reporting and dashboard visualization.
    """

    def track_run_metrics(self, scraped: int, matched: int, dur_ms: int):
        """Log key performance indicators for a pipeline run."""
        self.db.record_metric("scraped_count", float(scraped))
        self.db.record_metric("match_count", float(matched))
        self.db.record_metric("run_duration_ms", float(dur_ms))
        
        match_rate = (matched / scraped * 100) if scraped > 0 else 0
        self.db.record_metric("match_rate", match_rate)
        
        self.log_event("Metrics recorded", f"Match rate: {match_rate:.1f}%")

    def analyze_trends(self):
        """Computes insights over the last 7 days."""
        # This can be expanded to populate a daily_trends table
        stats = self.get_dashboard_data()
        self.log_event("Trend Analysis", f"Currently tracking {stats['companies']} companies and {stats['jobs']} jobs.")

    def get_dashboard_data(self) -> dict:
        """Fetch aggregated data for the dashboard UI."""
        return self.db.stats()
