import hashlib
import json
import logging
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

DOCUMENTS_DIR = settings.DOCUMENTS_DIR
TRANSCRIPTS_DIR = settings.TRANSCRIPTS_DIR
MANIFEST_PATH = settings.MANIFEST_PATH


def calculate_sha256(file_path: Path) -> str:
    """Calculate SHA-256 without loading the entire file into memory."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_deduplication_key(announcement: dict) -> str:
    """Generate a unique exchange announcement key."""
    exchange = str(announcement["exchange"]).upper()
    announcement_id = str(announcement.get("announcement_id") or "").strip()

    if announcement_id:
        return f"{exchange}:{announcement_id}"

    identifier = (
        announcement.get("symbol")
        or announcement.get("scrip_code")
        or "UNKNOWN"
    )
    return f"{exchange}:{identifier}:{announcement['attachment_url']}"


def load_latest_manifest_records() -> dict[str, dict]:
    """
    Read manifest.jsonl and return the latest merged record per deduplication_key.
    Prevents duplicate processing when append-only updates are written.
    """
    records_by_key: dict[str, dict] = {}
    if not MANIFEST_PATH.exists():
        return records_by_key

    with MANIFEST_PATH.open("r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("Invalid manifest JSON line skipped")
                continue

            key = record.get("deduplication_key")
            if not key and record.get("exchange"):
                key = get_deduplication_key(record)
                record["deduplication_key"] = key

            if not key:
                continue

            if key in records_by_key:
                records_by_key[key].update(record)
            else:
                records_by_key[key] = record

    return records_by_key


def load_manifest_index() -> tuple[set[str], dict[str, str]]:
    """
    Return successfully processed announcement IDs and known PDF hashes
    mapped to local file paths inside data/documents/.
    """
    processed_ids: set[str] = set()
    existing_hashes: dict[str, str] = {}

    records_by_key = load_latest_manifest_records()

    for key, record in records_by_key.items():
        status = record.get("status")
        successful = status in {
            "downloaded",
            "duplicate_content",
            "extracted",
            "summarized",
        }
        if successful:
            processed_ids.add(key)

        local_path = record.get("local_pdf_path")
        if not local_path:
            continue

        pdf_path = Path(local_path)
        if not pdf_path.is_file():
            continue

        try:
            content_hash = record.get("content_sha256") or calculate_sha256(pdf_path)
            if content_hash:
                existing_hashes.setdefault(content_hash, str(pdf_path))
        except OSError:
            logger.exception("Unable to index existing PDF: %s", pdf_path)

    # Also index any PDFs already present under data/documents/{nse,bse}
    for exchange in ("nse", "bse"):
        directory = DOCUMENTS_DIR / exchange
        if not directory.exists():
            continue
        for pdf_path in directory.rglob("*.pdf"):
            try:
                content_hash = calculate_sha256(pdf_path)
                existing_hashes.setdefault(content_hash, str(pdf_path))
            except OSError:
                logger.exception("Unable to hash existing PDF: %s", pdf_path)

    logger.info(
        "Manifest index loaded | processed=%s | unique_pdfs=%s",
        len(processed_ids),
        len(existing_hashes),
    )
    return processed_ids, existing_hashes


def save_manifest(record: dict) -> None:
    """Append a record to data/transcripts/manifest.jsonl."""
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST_PATH.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")