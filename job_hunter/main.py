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

import logging
import sys
from datetime import datetime, timezone

from config import load_config
from database import Database
from resume_analyzer import ResumeAnalyzer
from github_analyzer import GitHubAnalyzer
from profile_builder import ProfileBuilder
from company_finder import CompanyFinder
from career_page_detector import CareerPageDetector
from job_scraper import JobScraper
from job_matcher import JobMatcher
from telegram_notifier import TelegramNotifier
from scheduler import Scheduler
from utils import setup_logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run_pipeline() -> None:
    """Execute the complete job hunting pipeline (one full scan)."""

    # --------------------------------------------------
    # 1. Configuration
    # --------------------------------------------------
    cfg = load_config()
    logger.info("=== AI Job Hunting Agent | %s ===", datetime.now(timezone.utc).isoformat())
    logger.info("Target country: %s | GitHub: %s", cfg.country, cfg.github_username)

    # --------------------------------------------------
    # 2. Initialise shared services
    # --------------------------------------------------
    db = Database(cfg.db_path)

    # --------------------------------------------------
    # 3. Resume analysis
    # --------------------------------------------------
    resume_data = None
    try:
        analyzer = ResumeAnalyzer(groq_api_key=cfg.groq_api_key)
        resume_data = analyzer.analyze(cfg.resume_path)
    except FileNotFoundError:
        logger.warning(
            "Resume not found at '%s'. Skipping resume analysis.", cfg.resume_path
        )
    except Exception as exc:
        logger.error("Resume analysis failed: %s", exc)

    # --------------------------------------------------
    # 4. GitHub analysis
    # --------------------------------------------------
    github_data = None
    try:
        gh_analyzer = GitHubAnalyzer()
        github_data = gh_analyzer.analyze(cfg.github_username)
    except Exception as exc:
        logger.error("GitHub analysis failed: %s", exc)

    # --------------------------------------------------
    # 5. Build user profile (requires at least one source)
    # --------------------------------------------------
    if resume_data is None and github_data is None:
        logger.critical("No profile data available (resume + GitHub both failed). Aborting.")
        return

    from resume_analyzer import ResumeData
    from github_analyzer import GitHubData

    builder = ProfileBuilder()
    profile = builder.build(
        resume_data=resume_data or ResumeData(),
        github_data=github_data or GitHubData(username=cfg.github_username),
        country=cfg.country,
    )
    logger.info("User profile ready: %s skills, %s roles", len(profile.skills), len(profile.roles))

    # --------------------------------------------------
    # 6. Load companies filtered by country
    # --------------------------------------------------
    finder = CompanyFinder(db=db, csv_path=cfg.companies_csv)
    companies = finder.load_and_filter(cfg.country, limit=cfg.max_companies_per_run)

    if not companies:
        logger.warning("No companies found for country '%s'. Check companies.csv.", cfg.country)
        return

    # --------------------------------------------------
    # 7. Detect career pages
    # --------------------------------------------------
    detector = CareerPageDetector(timeout=cfg.request_timeout)
    companies_with_careers = detector.detect_many(companies)

    # Persist detected career URLs
    for company in companies_with_careers:
        if company.career_url:
            db.update_career_url(company.id, company.career_url)

    if not companies_with_careers:
        logger.warning("No career pages detected for any company. Done for this run.")
        return

    # --------------------------------------------------
    # 8. Scrape jobs + 9. LLM matching
    # --------------------------------------------------
    scraper = JobScraper(playwright_timeout=cfg.playwright_timeout)
    matcher = JobMatcher(
        groq_api_key=cfg.groq_api_key,
        threshold=cfg.match_score_threshold,
    )
    notifier = TelegramNotifier(
        bot_token=cfg.telegram_bot_token,
        chat_id=cfg.telegram_chat_id,
    )

    total_scraped = 0
    total_matched = 0

    for company in companies_with_careers:
        logger.info("Scraping %s @ %s", company.name, company.career_url)

        try:
            jobs = scraper.scrape(
                career_url=company.career_url,
                base_url=company.website,
            )
        except Exception as exc:
            logger.error("Scraping failed for %s: %s", company.name, exc)
            continue

        total_scraped += len(jobs)

        # Persist raw jobs (deduplication handled by DB)
        new_job_rows: list[dict] = []
        for job in jobs:
            job_id = db.insert_job(
                company_id=company.id,
                title=job.title,
                location=job.location,
                description=job.description,
                apply_link=job.apply_link,
            )
            if job_id:
                new_job_rows.append({"id": job_id, "job": job})

        if not new_job_rows:
            logger.debug("No new jobs for %s (all already seen).", company.name)
            continue

        # Run LLM matching on new jobs only
        new_jobs = [r["job"] for r in new_job_rows]
        matches = matcher.filter_matches(new_jobs, profile, company_name=company.name)
        total_matched += len(matches)

        # Persist matched jobs
        for match in matches:
            # Find the corresponding DB job_id
            for row, job in zip(new_job_rows, new_jobs):
                if job.apply_link == match.job.apply_link:
                    db.insert_matched_job(
                        job_id=row["id"],
                        score=match.score,
                        reason=match.reason,
                    )
                    break

    logger.info(
        "Run complete — scraped: %d | matched: %d", total_scraped, total_matched
    )

    # --------------------------------------------------
    # 10. Send Telegram alerts for all pending notifications
    # --------------------------------------------------
    pending = db.get_unnotified_matched_jobs()
    if pending:
        notified_ids = notifier.send_job_alerts(pending)
        db.mark_notified(notified_ids)
    else:
        logger.info("No new Telegram alerts to send.")

    # --------------------------------------------------
    # 11. Log DB stats
    # --------------------------------------------------
    stats = db.stats()
    logger.info(
        "DB stats → companies: %d | jobs: %d | matched: %d | notified: %d",
        stats["companies"], stats["jobs"], stats["matched_jobs"], stats["notified"],
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    setup_logging(logging.INFO)

    cfg = load_config()
    scheduler = Scheduler(interval_hours=cfg.scheduler_interval_hours)

    try:
        scheduler.start(run_pipeline)
    except KeyboardInterrupt:
        logger.info("Shutting down. Goodbye!")
        sys.exit(0)


if __name__ == "__main__":
    main()
