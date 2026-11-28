import logging
import time
from datetime import date

import httpx

from app.core.config import INITIAL_COMPANIES, settings
from app.services.common.manifest import (
    get_deduplication_key,
    load_manifest_index,
    save_manifest,
)
from app.services.common.pdf_downloader import download_pdf

logger = logging.getLogger(__name__)

CONCALL_SUBJECT = "Analysts/Institutional Investor Meet/Con. Call Updates"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Safari/537.36"
)


def _get_nse_headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": settings.NSE_REFERER,
    }


def warmup_nse_session(client: httpx.Client) -> None:
    """Visit NSE homepage to initialize Akamai/session cookies."""
    try:
        client.get(settings.NSE_HOME_URL, timeout=20.0)
        time.sleep(0.5)
    except httpx.HTTPError as exc:
        logger.warning("NSE session warmup failed (continuing anyway): %s", exc)


def normalize_announcement(item: dict) -> dict | None:
    """Normalize NSE announcement and keep only concall transcript PDFs."""
    symbol = str(item.get("symbol") or "").strip().upper()
    attachment_url = str(item.get("attchmntFile") or "").strip()

    if not symbol or not attachment_url or not attachment_url.lower().endswith(".pdf"):
        return None

    subject = str(item.get("desc") or item.get("subject") or "").strip()
    description = str(item.get("attchmntText") or "").strip()
    searchable = f"{subject} {description}".lower()

    if "transcript" not in searchable:
        return None

    is_concall = any(
        phrase in searchable
        for phrase in (
            "conference call",
            "con. call",
            "concall",
            "investor meet",
            "institutional investor",
            "earnings call",
        )
    )
    if not is_concall:
        return None

    return {
        "exchange": "NSE",
        "announcement_id": str(item.get("seq_id") or ""),
        "symbol": symbol,
        "scrip_code": INITIAL_COMPANIES.get(symbol, ""),
        "company_name": str(item.get("sm_name") or "").strip(),
        "subject": subject,
        "description": description,
        "announcement_date": str(item.get("an_dt") or ""),
        "attachment_url": attachment_url,
        "attachment_size": item.get("attFileSize"),
    }


def fetch_announcements(
    client: httpx.Client,
    symbol: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    max_retries: int = 3,
) -> list[dict]:
    params = {
        "index": "equities",
        "reqXbrl": "false",
        "subject": CONCALL_SUBJECT,
    }
    if symbol:
        params["symbol"] = symbol.upper()
    if from_date:
        params["from_date"] = from_date.strftime("%d-%m-%Y")
    if to_date:
        params["to_date"] = to_date.strftime("%d-%m-%Y")

    logger.info("Fetching NSE | symbol=%s | from=%s | to=%s", symbol or "ALL", from_date, to_date)

    last_exc: Exception | None = None
    payload = None

    for attempt in range(1, max_retries + 1):
        try:
            response = client.get(settings.NSE_API_URL, params=params)
            if response.status_code in (401, 403):
                logger.warning(
                    "NSE returned %s (attempt %s/%s); refreshing session cookies",
                    response.status_code,
                    attempt,
                    max_retries,
                )
                warmup_nse_session(client)
                time.sleep(attempt * 1.5)
                continue
            response.raise_for_status()
            payload = response.json()
            break
        except (httpx.HTTPError, ValueError) as exc:
            last_exc = exc
            if attempt == max_retries:
                raise
            time.sleep(attempt * 2)

    if payload is None:
        raise RuntimeError(f"NSE API fetch failed after {max_retries} retries: {last_exc}")

    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        records = payload.get("data", [])
    else:
        raise ValueError("Unexpected NSE API response")

    announcements = []
    for record in records:
        if not isinstance(record, dict):
            continue
        normalized = normalize_announcement(record)
        if normalized:
            announcements.append(normalized)

    return announcements


def run_nse_ingestion(
    symbols: list[str] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    """Run complete NSE ingestion into data/documents/nse/."""
    if from_date is None or to_date is None:
        raise ValueError("from_date and to_date are required")
    if from_date > to_date:
        raise ValueError("Invalid date range")

    processed_ids, existing_hashes = load_manifest_index()

    stats = {
        "exchange": "NSE",
        "companies_requested": len(symbols) if symbols else 1,
        "announcements_found": 0,
        "downloaded": 0,
        "duplicates": 0,
        "attachment_unavailable": 0,
        "failed": 0,
    }

    targets = symbols if symbols else [None]

    with httpx.Client(headers=_get_nse_headers(), timeout=60.0, follow_redirects=True) as client:
        warmup_nse_session(client)

        for symbol in targets:
            try:
                announcements = fetch_announcements(client, symbol, from_date, to_date)
                stats["announcements_found"] += len(announcements)
                time.sleep(0.5)
            except Exception:
                logger.exception("NSE announcement fetch failed | symbol=%s", symbol or "ALL")
                stats["failed"] += 1
                continue

            for announcement in announcements:
                key = get_deduplication_key(announcement)
                if key in processed_ids:
                    stats["duplicates"] += 1
                    continue

                announcement["deduplication_key"] = key

                try:
                    result = download_pdf(client, announcement, existing_hashes)
                    announcement.update({
                        "status": result["status"],
                        "content_sha256": result["sha256"],
                        "file_size_bytes": result["size"],
                        "duplicate_of": result["duplicate_of"],
                        "local_pdf_path": str(result["path"]) if result["path"] else None,
                    })
                    save_manifest(announcement)
                    processed_ids.add(key)

                    if result["status"] == "downloaded":
                        existing_hashes[result["sha256"]] = str(result["path"])
                        stats["downloaded"] += 1
                    else:
                        stats["duplicates"] += 1

                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 404:
                        announcement["status"] = "attachment_unavailable"
                        stats["attachment_unavailable"] += 1
                    else:
                        announcement["status"] = "failed"
                        stats["failed"] += 1
                    announcement["error"] = str(exc)
                    save_manifest(announcement)
                    logger.exception("NSE attachment HTTP failure | %s", announcement["attachment_url"])

                except Exception as exc:
                    announcement["status"] = "failed"
                    announcement["error"] = str(exc)
                    save_manifest(announcement)
                    stats["failed"] += 1
                    logger.exception("NSE PDF download failed")

    logger.info("NSE ingestion completed: %s", stats)
    return stats