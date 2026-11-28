import argparse
import logging

from app.services.summarization import run_summarization_batch


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run AI summarization on extracted concall transcripts in data/extracted/"
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Optional company symbol under data/extracted/ (e.g. INFY)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-generate summaries even if JSON/MD files already exist",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    stats, _ = run_summarization_batch(symbol=args.symbol, force=args.force)

    print("\n========= SUMMARIZATION SUMMARY =========")
    for key, value in stats.items():
        print(f"{key}: {value}")
    print("=========================================\n")


if __name__ == "__main__":
    main()