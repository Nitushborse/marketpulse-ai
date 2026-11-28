
import logging

from datetime import date

from app.services.ingestion.nse import run_nse_ingestion
from app.services.ingestion.bse import run_bse_ingestion


logger = logging.getLogger(__name__)


def run_all_ingestion(
    nse_symbols: list[str] | None = None,
    bse_scrip_codes: list[str] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:

    logger.info("Starting MarketPulse AI ingestion")

    results = {}

    try:
        results["NSE"] = run_nse_ingestion(
            symbols=nse_symbols,
            from_date=from_date,
            to_date=to_date,
        )

    except Exception as exc:
        logger.exception("NSE ingestion failed")
        results["NSE"] = {
            "error": str(exc)
        }

    try:
        results["BSE"] = run_bse_ingestion(
            scrip_codes=bse_scrip_codes,
            from_date=from_date,
            to_date=to_date,
        )

    except Exception as exc:
        logger.exception("BSE ingestion failed")
        results["BSE"] = {
            "error": str(exc)
        }

    logger.info("Complete ingestion finished")

    return results
