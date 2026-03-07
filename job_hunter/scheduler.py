"""
scheduler.py
------------
Wraps the main pipeline in a schedule-based loop.
The pipeline runs immediately on start, then every N hours.
"""

import logging
import time
from typing import Callable

import schedule

logger = logging.getLogger(__name__)


class Scheduler:
    """Schedules the job hunting pipeline on a fixed interval."""

    def __init__(self, interval_hours: int = 6):
        self._interval = interval_hours

    def start(self, pipeline_fn: Callable[[], None]) -> None:
        """
        Start the scheduling loop.

        Args:
            pipeline_fn: The callable to run (e.g. main pipeline function).
                         Called once immediately, then every interval_hours.
        """
        logger.info(
            "Scheduler started — running pipeline every %d hours.", self._interval
        )

        # Run immediately at startup
        self._safe_run(pipeline_fn)

        # Schedule periodic runs
        schedule.every(self._interval).hours.do(self._safe_run, pipeline_fn)

        while True:
            schedule.run_pending()
            time.sleep(60)  # Check every minute

    @staticmethod
    def _safe_run(fn: Callable[[], None]) -> None:
        """Run the pipeline and catch all exceptions to keep the scheduler alive."""
        try:
            logger.info("> Pipeline run starting...")
            fn()
            logger.info("[OK] Pipeline run complete.")
        except Exception as exc:
            logger.exception("Pipeline run failed with error: %s", exc)
