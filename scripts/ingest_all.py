
import argparse
import logging

from datetime import date, timedelta

from app.services.ingestion.orchestrator import run_all_ingestion
from app.core.config import INITIAL_COMPANIES



def main():

    parser = argparse.ArgumentParser(
        description="MarketPulse AI - NSE + BSE ingestion"
    )

    selection = parser.add_mutually_exclusive_group()

    selection.add_argument(
        "--symbol",
        type=str,
        help="Fetch one company, e.g. TCS",
    )

    selection.add_argument(
        "--initial-companies",
        action="store_true",
        help="Fetch initial five companies",
    )

    selection.add_argument(
        "--all",
        action="store_true",
        help="Fetch all available companies",
    )

    parser.add_argument(
        "--from-date",
        type=date.fromisoformat,
        help="Start date YYYY-MM-DD",
    )

    parser.add_argument(
        "--to-date",
        type=date.fromisoformat,
        help="End date YYYY-MM-DD",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | "
            "%(name)s | %(message)s"
        ),
    )

    today = date.today()

    from_date = (
        args.from_date or today - timedelta(days=7)
    )

    to_date = args.to_date or today

    if from_date > to_date:
        parser.error("Invalid date range")

    if args.symbol:

        symbol = args.symbol.strip().upper()

        if symbol not in INITIAL_COMPANIES:
            parser.error(
                "Company not found in initial mapping. "
                "Add its BSE scrip code before using this option."
            )

        nse_symbols = [symbol]

        bse_scrip_codes = [
            INITIAL_COMPANIES[symbol]
        ]

    elif args.initial_companies:

        nse_symbols = list(INITIAL_COMPANIES.keys())

        bse_scrip_codes = list(
            INITIAL_COMPANIES.values()
        )

    else:

        nse_symbols = None
        bse_scrip_codes = None

    results = run_all_ingestion(
        nse_symbols=nse_symbols,
        bse_scrip_codes=bse_scrip_codes,
        from_date=from_date,
        to_date=to_date,
    )

    print("\n========== MARKETPULSE INGESTION ==========")

    for exchange, stats in results.items():

        print(f"\n{exchange}")

        for key, value in stats.items():
            print(f"{key}: {value}")

    print("\n============================================")


if __name__ == "__main__":
    main()
