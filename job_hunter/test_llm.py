
import logging
from config import load_config
from database import Database
from agents.matching_agent import MatchingAgent
from models import JobListing, UserProfile

def test_llm_call():
    cfg = load_config()
    db = Database(cfg.db_path)
    matcher = MatchingAgent(cfg, db)
    
    sample_job = JobListing(
        title="Senior Python Developer",
        location="Remote",
        description="Looking for an expert in Python, FastAPI, and Groq LLMs. 10 years experience required.",
        company_name="TestCorp"
    )
    
    sample_profile = UserProfile(
        skills=["Python", "FastAPI", "Groq", "SQL"],
        technologies=["Docker", "AWS"],
        roles=["Senior Developer"],
        seniority_level="Senior",
        summary="Experienced Python developer with 12 years of experience building scalable APIs."
    )
    
    print("\n[TEST] Forcing MatchingAgent.score_job call...")
    results = matcher.score_job(sample_job, sample_profile, "TestCorp")
    
    if results:
        print(f"\n[TEST] SUCCESS! Score: {results.get('final_score')}")
        print(f"[TEST] Reasoning: {results.get('reasoning')}")
    else:
        print("\n[TEST] FAILED: No results from MatchingAgent.")

if __name__ == "__main__":
    test_llm_call()
