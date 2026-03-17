"""
decision_agent.py
-----------------
Agent responsible for determining the next action for a matched job.
"""

from agents.base import BaseAgent

class DecisionAgent(BaseAgent):
    """
    Decides whether to notify, ignore, or watchlist a job.
    """

    def decide(self, match_results: dict, job_id: int) -> str:
        """
        Makes a logic-based decision on a match.
        """
        score = match_results.get("final_score", 0)
        skill_gaps = match_results.get("skill_gaps", [])
        threshold = self.config.match_score_threshold
        
        # Log skill gaps if significant
        if skill_gaps:
            for skill in skill_gaps:
                self.db.update_skill_gap(skill, impact_score=round(score/2))
        
        # State Logic
        if score >= threshold:
            return "NOTIFY"
        elif score >= threshold - 1:
            return "WATCHLIST"
        elif score >= threshold - 3:
            return "IGNORE"
        else:
            return "REJECT"
