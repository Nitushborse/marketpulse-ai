import logging
import time
from datetime import date

import httpx

from app.core.config import SCRIP_TO_SYMBOL, settings
from app.services.common.manifest import (
    get_deduplication_key,
    load_manifest_index,
    save_manifest,
)
from app.services.common.pdf_downloader import download_pdf

logger = logging.getLogger(__name__)

BSE_CATEGORY = "Company Update"
BSE_SUBCATEGORY = "Earnings Call Transcript"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Safari/537.36"
)


def _get_bse_headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": settings.BSE_ORIGIN,
        "Referer": settings.BSE_REFERER,
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-site",
    }


def warmup_bse_session(client: httpx.Client) -> None:
    """Visit BSE announcements page to obtain session cookies before API calls."""
    try:
        client.get(
            settings.BSE_HOME_URL,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=20.0,
        )
        time.sleep(0.5)
    except httpx.HTTPError as exc:
        logger.warning("BSE session warmup failed (continuing anyway): %s", exc)


def normalize_announcement(item: dict) -> dict | None:
    news_id = str(item.get("NEWSID") or "").strip()
    scrip_code = str(item.get("SCRIP_CD") or "").strip()
    attachment_name = str(item.get("ATTACHMENTNAME") or "").strip()

    if not news_id or not scrip_code or not attachment_name:
        return None

    category = str(item.get("CATEGORYNAME") or "").strip()
    subcategory = str(item.get("SUBCATNAME") or "").strip()

    if category.casefold() != BSE_CATEGORY.casefold():
        return None
    if subcategory.casefold() != BSE_SUBCATEGORY.casefold():
        return None
    if "/" in attachment_name or "\\" in attachment_name or not attachment_name.lower().endswith(".pdf"):
        return None

    attachment_base = settings.BSE_ATTACHMENT_URL.rstrip("/")

    return {
        "exchange": "BSE",
        "announcement_id": news_id,
        "symbol": SCRIP_TO_SYMBOL.get(scrip_code, ""),
        "scrip_code": scrip_code,
        "company_name": str(item.get("SLONGNAME") or "").strip(),
        "subject": str(item.get("NEWSSUB") or "").strip(),
        "description": str(item.get("HEADLINE") or "").strip(),
        "announcement_date": str(item.get("DT_TM") or item.get("NEWS_DT") or "").strip(),
        "category": category,
        "subcategory": subcategory,
        "attachment_name": attachment_name,
        "attachment_url": f"{attachment_base}/{attachment_name}",
        "attachment_size": item.get("Fld_Attachsize"),
    }


def fetch_announcements(
    client: httpx.Client,
    scrip_code: str | None,
    from_date: date,
    to_date: date,
    max_retries: int = 3,
) -> list[dict]:
    announcements = []
    page_no = 1
    seen_ids: set[str] = set()

    while True:
        params = {
            "pageno": page_no,
            "strCat": BSE_CATEGORY,
            "strPrevDate": from_date.strftime("%Y%m%d"),
            "strScrip": scrip_code or "",
            "strSearch": "P",
            "strToDate": to_date.strftime("%Y%m%d"),
            "strType": "C",
            "subcategory": BSE_SUBCATEGORY,
        }

        logger.info("Fetching BSE | scrip=%s | page=%s", scrip_code or "ALL", page_no)

        payload = None
        for attempt in range(1, max_retries + 1):
            try:
                response = client.get(settings.BSE_API_URL, params=params)
                if response.status_code == 403 and attempt < max_retries:
                    logger.warning("BSE returned 403 (attempt %s/%s); refreshing session", attempt, max_retries)
                    warmup_bse_session(client)
                    time.sleep(attempt * 1.5)
                    continue
                response.raise_for_status()
                payload = response.json()
                break
            except (httpx.HTTPError, ValueError):
                if attempt == max_retries:
                    raise
                time.sleep(attempt * 1.5)

        if not isinstance(payload, dict):
            raise ValueError("Unexpected BSE API response")

        records = payload.get("Table") or []
        if not isinstance(records, list) or not records:
            break

        new_records = 0
        for record in records:
            if not isinstance(record, dict):
                continue
            news_id = str(record.get("NEWSID") or "")
            if news_id in seen_ids:
                continue
            seen_ids.add(news_id)
            new_records += 1

            normalized = normalize_announcement(record)
            if normalized:
                announcements.append(normalized)

        total_pages = payload.get("TotalPageCnt")
        if total_pages is not None:
            try:
                if page_no >= int(total_pages):
                    break
            except (TypeError, ValueError):
                pass

        if new_records == 0:
            break

        page_no += 1
        time.sleep(0.3)

    logger.info("BSE announcements found: %s", len(announcements))
    return announcements


def run_bse_ingestion(
    scrip_codes: list[str] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    if from_date is None or to_date is None:
        raise ValueError("Both dates are required")
    if from_date > to_date:
        raise ValueError("Invalid date range")

    processed_ids, existing_hashes = load_manifest_index()

    stats = {
        "exchange": "BSE",
        "companies_requested": len(scrip_codes) if scrip_codes else 1,
        "announcements_found": 0,
        "downloaded": 0,
        "duplicates": 0,
        "attachment_unavailable": 0,
        "failed": 0,
    }

    targets = scrip_codes if scrip_codes else [None]

    with httpx.Client(headers=_get_bse_headers(), timeout=60.0, follow_redirects=True) as client:
        warmup_bse_session(client)

        for scrip_code in targets:
            try:
                announcements = fetch_announcements(client, scrip_code, from_date, to_date)
                stats["announcements_found"] += len(announcements)
                time.sleep(0.4)
            except Exception:
                logger.exception("BSE announcement fetch failed | scrip=%s", scrip_code or "ALL")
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
                    logger.exception("BSE PDF HTTP error | %s", announcement["attachment_url"])

                except Exception as exc:
                    announcement["status"] = "failed"
                    announcement["error"] = str(exc)
                    save_manifest(announcement)
                    stats["failed"] += 1
                    logger.exception("BSE PDF download failed")

    logger.info("BSE ingestion completed: %s", stats)
    return stats