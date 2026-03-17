"""
main.py
-------
Entry point for the AI Job Hunting Agent.

Orchestrates the full pipeline:
  1.  Load configuration
  2.  Analyze resume (PDF → LLM)
  3.  Analyze GitHub profile
  4.  Build unified user profile
  5.  Load companies from CSV → filter by country
  6.  Detect career pages
  7.  Scrape job listings
  8.  LLM job matching (score >= threshold)
  9.  Send Telegram alerts
  10. Store results in SQLite
  11. Run on a schedule (every N hours)
"""

import argparse
import threading
import logging
import sys
from datetime import datetime, timezone
from config import load_config
from database import Database
from scheduler import Scheduler
from agents.orchestrator import Orchestrator
from utils import setup_logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run_pipeline() -> None:
    """Execute the complete job hunting pipeline using the Multi-Agent Orchestrator."""

    # 1. Configuration & DB
    cfg = load_config()
    db = Database(cfg.db_path)
    logger.info("=== AI Job Hunting Agent | %s ===", datetime.now(timezone.utc).isoformat())

    # 2. Company Discovery
    from company_finder import CompanyFinder
    finder = CompanyFinder(db=db, csv_path=cfg.companies_csv)
    companies = finder.load_and_filter(cfg.country, limit=cfg.max_companies_per_run)

    if not companies:
        logger.warning("No companies found for country '%s'.", cfg.country)
        return

    # 3. Multi-Agent Orchestration
    orchestrator = Orchestrator(cfg, db)
    
    start_time = datetime.now()
    total_scraped, total_matched = orchestrator.run_full_scan(companies)
    duration = (datetime.now() - start_time).total_seconds() * 1000

    # 4. Analytics
    orchestrator.analytics_agent.track_run_metrics(total_scraped, total_matched, int(duration))

    logger.info(
        "Run complete — scraped: %d | matched: %d | duration: %ds", 
        total_scraped, total_matched, duration/1000
    )
    print("\n" + "="*50)
    print(f"🚀 FINISHED ONE RUN | Total Scraped: {total_scraped} | Matches Found: {total_matched}")
    print("="*50 + "\n")

    # 5. DB Stats
    stats = db.stats()
    logger.info(
        "DB summary -> companies: %d | jobs: %d | matched: %d | applied: %d",
        stats["companies"], stats["jobs"], stats["matched_jobs"], stats["applied_jobs"]
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def start_dashboard() -> None:
    """Start the Flask dashboard in a separate process/thread."""
    from dashboard.app import app
    cfg = load_config()
    logger.info("Starting dashboard on port %d...", cfg.dashboard_port)
    app.run(host="0.0.0.0", port=cfg.dashboard_port, debug=False, use_reloader=False)

def main() -> None:
    parser = argparse.ArgumentParser(description="AI Job Hunting Platform - Control CLI")
    parser.add_argument("--now", action="store_true", help="Run the pipeline once immediately")
    parser.add_argument("--scheduler", action="store_true", help="Start the pipeline on a schedule")
    parser.add_argument("--dashboard", action="store_true", help="Start the Flask dashboard")
    parser.add_argument("--all", action="store_true", help="Run both scheduler and dashboard")
    
    args = parser.parse_args()
    
    setup_logging(logging.INFO)
    cfg = load_config()
    
    if not any([args.now, args.scheduler, args.dashboard, args.all]):
        parser.print_help()
        return

    if args.now:
        logger.info("Executing immediate pipeline run...")
        run_pipeline()

    if args.all:
        logger.info("Starting complete career operating system (Scheduler + Dashboard)...")
        # Start dashboard in a thread
        db_thread = threading.Thread(target=start_dashboard, daemon=True)
        db_thread.start()
        
        # Run scheduler in main thread
        scheduler = Scheduler(interval_hours=cfg.scheduler_interval_hours)
        scheduler.start(run_pipeline)
        return

    if args.scheduler:
        logger.info("Starting job hunter scheduler...")
        scheduler = Scheduler(interval_hours=cfg.scheduler_interval_hours)
        scheduler.start(run_pipeline)

    if args.dashboard:
        start_dashboard()


if __name__ == "__main__":
    main()
