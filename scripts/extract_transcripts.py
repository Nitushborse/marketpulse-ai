
import json
import logging

from pathlib import Path

from app.services.common.manifest import MANIFEST_PATH, save_manifest

from app.services.extraction.pdf_extractor import extract_pdf


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(name)s | %(message)s"
    ),
)

logger = logging.getLogger(__name__)


def main():

    if not MANIFEST_PATH.exists():
        logger.warning("Manifest does not exist")
        return

    records = []

    with MANIFEST_PATH.open(
        "r",
        encoding="utf-8",
    ) as file:

        for line in file:

            try:
                records.append(json.loads(line))

            except json.JSONDecodeError:
                logger.warning("Invalid manifest line skipped")

    stats = {
        "total_records": len(records),
        "extracted": 0,
        "already_extracted": 0,
        "failed": 0,
    }

    for record in records:

        if record.get("status") != "downloaded":
            continue

        pdf_path = record.get("local_pdf_path")

        if not pdf_path:
            continue

        try:

            result = extract_pdf(
                Path(pdf_path),
                record,
            )

            if result["status"] == "already_extracted":

                stats["already_extracted"] += 1
                continue

            record["extraction_status"] = "completed"
            record["extracted_text_path"] = result["text_path"]
            record["extracted_json_path"] = result["json_path"]
            record["page_count"] = result["page_count"]
            record["character_count"] = result["character_count"]

            save_manifest(record)

            stats["extracted"] += 1

        except Exception as exc:

            logger.exception(
                "Extraction failed | PDF=%s",
                pdf_path,
            )

            record["extraction_status"] = "failed"
            record["extraction_error"] = str(exc)

            save_manifest(record)

            stats["failed"] += 1

    logger.info("Extraction summary: %s", stats)

    print("\n========== EXTRACTION SUMMARY ==========")

    for key, value in stats.items():
        print(f"{key}: {value}")

    print("=========================================")


if __name__ == "__main__":
    main()
