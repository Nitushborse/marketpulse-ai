import logging

from app.services.common.db_sync import sync_all_local_summaries_to_db
from app.core.config import COMPANY_SECTORS, INITIAL_COMPANIES, SCRIP_TO_SYMBOL, settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    stats = sync_all_local_summaries_to_db()

    print("\n=========== DB SYNC SUMMARY ===========")
    for key, value in stats.items():
        print(f"{key}: {value}")
    print("=======================================\n")


if __name__ == "__main__":
    main()