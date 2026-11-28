import argparse
import logging
from datetime import date, timedelta

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import INITIAL_COMPANIES
from app.services.ingestion.orchestrator import run_all_ingestion
from app.services.summarization import run_summarization_batch
from scripts.extract_transcripts import main as extract_main

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def run_pipeline() -> None:
    today = date.today()
    from_date = today - timedelta(days=7)

    logger.info("Stage 1: Scheduled ingestion started")
    results = run_all_ingestion(
        nse_symbols=list(INITIAL_COMPANIES.keys()),
        bse_scrip_codes=list(INITIAL_COMPANIES.values()),
        from_date=from_date,
        to_date=today,
    )
    logger.info("Ingestion result: %s", results)

    logger.info("Stage 2: Starting transcript extraction")
    extract_main()

    logger.info("Stage 3: Starting AI summarization")
    sum_stats, _ = run_summarization_batch()
    logger.info("Summarization result: %s", sum_stats)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval-hours", type=int, default=6)
    args = parser.parse_args()

    if args.interval_hours < 1:
        parser.error("Interval must be at least one hour")

    scheduler = BlockingScheduler()
    run_pipeline()

    scheduler.add_job(
        run_pipeline,
        trigger="interval",
        hours=args.interval_hours,
        id="marketpulse_pipeline",
        max_instances=1,
        coalesce=True,
    )

    logger.info("Scheduler started | interval=%s hours", args.interval_hours)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()