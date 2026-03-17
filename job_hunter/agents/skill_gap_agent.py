"""
skill_gap_agent.py
------------------
Agent responsible for analyzing missed opportunities and identifying skill gaps.
"""

from agents.base import BaseAgent

class SkillGapAgent(BaseAgent):
    """
    Analyzes high-impact missing skills across target roles.
    """

    def analyze_gaps(self):
        """
        Aggregates skill gaps from the database and returns top priorities.
        """
        with self.db._connect() as conn:
            rows = conn.execute(
                "SELECT skill, frequency, impact_score FROM skill_gaps ORDER BY frequency DESC, impact_score DESC LIMIT 10"
            ).fetchall()
            
            gaps = [dict(r) for r in rows]
            return gaps
