"""
tailoring_agent.py
------------------
Agent responsible for job-specific resume customization and keyword optimization.
"""

from agents.base import BaseAgent

class TailoringAgent(BaseAgent):
    """
    Generates tailored bullet points and summaries based on job descriptions.
    """

    def generate_tailored_support(self, job_title: str, job_description: str, profile_summary: str):
        """
        Creates actionable resume/application improvements.
        """
        prompt = f"""
        CREATE TAILORED APPLICATION SUPPORT:
        ---
        TARGET ROLE: {job_title}
        DESCRIPTION: {job_description[:1500]}
        CANDIDATE SUMMARY: {profile_summary}
        ---
        Based on the above, provide:
        1. A 2-sentence tailored professional summary for this specific job.
        2. 3 bullet points from the candidate's experience to emphasize or rewrite.
        3. Top 5 keywords to include in the application.
        
        Respond ONLY with a JSON object.
        """
        
        raw = self.ask_llm(prompt)
        try:
            import json
            # Generic cleanup if needed
            if raw.startswith("```"): raw = raw.split("```")[1].replace("json", "")
            return json.loads(raw.strip())
        except:
            return None
