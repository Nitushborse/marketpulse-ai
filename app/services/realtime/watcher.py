import asyncio
from datetime import date, datetime, timedelta, timezone
import inspect
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import joinedload

from app.core.config import INITIAL_COMPANIES, settings
from app.database.session import SessionLocal
from app.models.announcement import Announcement
from app.models.summary import Summary
from app.models.transcript import Transcript
from app.services.common.manifest import (
    load_latest_manifest_records,
    save_manifest,
)
from app.services.extraction.pdf_extractor import extract_pdf
from app.services.ingestion.orchestrator import run_all_ingestion
from app.services.realtime.ws_manager import ws_manager
from app.services.summarization import run_summarization_batch

logger = logging.getLogger(__name__)

_pipeline_lock = asyncio.Lock()

pipeline_state: dict[str, Any] = {
    "running": False,
    "watch_mode": getattr(settings, "WATCH_MODE", "watchlist"),
    "last_run_at": None,
    "last_result": None,
    "last_error": None,
}


def _extract_pending_manifest_records() -> dict[str, int]:
    """Run Stage 2 extraction for downloaded PDFs not yet extracted."""
    records = list(load_latest_manifest_records().values())
    stats = {"extracted": 0, "skipped": 0, "failed": 0}

    for record in records:
        if record.get("status") != "downloaded":
            continue
        if record.get("extraction_status") == "completed":
            stats["skipped"] += 1
            continue

        pdf_path = record.get("local_pdf_path")
        if not pdf_path or not Path(pdf_path).is_file():
            continue

        try:
            result = extract_pdf(Path(pdf_path), record)
            if result["status"] == "already_extracted":
                stats["skipped"] += 1
                continue

            updated = dict(record)
            updated.update({
                "extraction_status": "completed",
                "extracted_text_path": result["text_path"],
                "extracted_json_path": result["json_path"],
                "page_count": result["page_count"],
                "character_count": result["character_count"],
            })
            save_manifest(updated)
            stats["extracted"] += 1
        except Exception as exc:
            logger.exception("Extraction failed | pdf=%s", pdf_path)
            updated = dict(record)
            updated.update({
                "extraction_status": "failed",
                "extraction_error": str(exc),
            })
            save_manifest(updated)
            stats["failed"] += 1

    return stats


def _fetch_db_summaries_by_keys(dedup_keys: set[str]) -> list[dict[str, Any]]:
    """Load persisted DB summary records so WebSocket events match REST responses."""
    if not dedup_keys:
        return []

    db = SessionLocal()
    try:
        rows = db.scalars(
            select(Summary)
            .options(
                joinedload(Summary.transcript)
                .joinedload(Transcript.announcement)
                .joinedload(Announcement.company)
            )
            .order_by(desc(Summary.created_at))
        ).all()

        matched: list[dict[str, Any]] = []
        for row in rows:
            s_json = row.summary_json or {}
            if s_json.get("deduplication_key") in dedup_keys:
                transcript = row.transcript
                announcement = transcript.announcement
                company = announcement.company
                matched.append({
                    "id": row.id,
                    "company_id": company.id,
                    "company_name": company.name,
                    "symbol": company.symbol,
                    "sector": company.sector,
                    "exchange": announcement.source,
                    "quarter": s_json.get("quarter") or transcript.quarter or "Unknown",
                    "financial_year": transcript.financial_year,
                    "call_date": s_json.get("call_date") or "",
                    "management_tone": s_json.get("management_tone", "Unknown"),
                    "model_name": row.model_name,
                    "source_url": announcement.attachment_url or s_json.get("source_url", ""),
                    "page_count": transcript.page_count,
                    "tldr": s_json.get("tldr", []),
                    "created_at": row.created_at.isoformat(),
                    "summary_json": s_json,
                    "summary_markdown": row.summary_markdown,
                })
        return matched
    finally:
        db.close()


def _run_pipeline_sync(
    lookback_days: int,
    max_items: int,
    mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    today = date.today()
    from_date = today - timedelta(days=lookback_days)

    if mode == "watchlist":
        nse_symbols = list(INITIAL_COMPANIES.keys())
        bse_scrips = list(INITIAL_COMPANIES.values())
    else:
        nse_symbols = None
        bse_scrips = None

    ingest_kwargs: dict[str, Any] = {
        "nse_symbols": nse_symbols,
        "bse_scrip_codes": bse_scrips,
        "from_date": from_date,
        "to_date": today,
    }
    if "max_downloads_per_exchange" in inspect.signature(run_all_ingestion).parameters:
        ingest_kwargs["max_downloads_per_exchange"] = max_items

    ingest_stats = run_all_ingestion(**ingest_kwargs)
    extract_stats = _extract_pending_manifest_records()

    sum_kwargs: dict[str, Any] = {}
    if "max_items" in inspect.signature(run_summarization_batch).parameters:
        sum_kwargs["max_items"] = max_items

    sum_stats, new_summaries = run_summarization_batch(**sum_kwargs)

    new_keys = {s.deduplication_key for s in new_summaries if s.deduplication_key}
    broadcast_items = _fetch_db_summaries_by_keys(new_keys)

    cycle_result = {
        "mode": mode,
        "lookback_days": lookback_days,
        "max_items": max_items,
        "ingestion": ingest_stats,
        "extraction": extract_stats,
        "summarization": sum_stats,
        "new_summaries_count": len(broadcast_items),
    }
    return cycle_result, broadcast_items


async def run_pipeline_once(
    lookback_days: int | None = None,
    max_items: int | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    """Execute one full Ingest -> Extract -> Summarize -> Broadcast cycle."""
    if _pipeline_lock.locked():
        return {"status": "already_running"}

    resolved_days = (
        lookback_days
        if lookback_days is not None
        else getattr(settings, "WATCH_LOOKBACK_DAYS", 7)
    )
    resolved_max = (
        max_items
        if max_items is not None
        else getattr(settings, "MAX_NEW_PER_CYCLE", 5)
    )
    resolved_mode = (mode or getattr(settings, "WATCH_MODE", "watchlist")).strip().lower()

    async with _pipeline_lock:
        pipeline_state["running"] = True
        pipeline_state["watch_mode"] = resolved_mode
        pipeline_state["last_error"] = None
        await ws_manager.broadcast(
            "pipeline_status",
            {"running": True, "watch_mode": resolved_mode},
        )

        try:
            cycle_result, new_items = await asyncio.to_thread(
                _run_pipeline_sync,
                resolved_days,
                resolved_max,
                resolved_mode,
            )
            pipeline_state["last_run_at"] = datetime.now(timezone.utc).isoformat()
            pipeline_state["last_result"] = cycle_result

            for item in new_items:
                await ws_manager.broadcast("new_summary", item)

            return {"status": "completed", **cycle_result}

        except Exception as exc:
            logger.exception("Pipeline cycle failed")
            pipeline_state["last_error"] = str(exc)
            return {"status": "failed", "error": str(exc)}

        finally:
            pipeline_state["running"] = False
            await ws_manager.broadcast(
                "pipeline_status",
                {
                    "running": False,
                    "watch_mode": resolved_mode,
                    "last_run_at": pipeline_state["last_run_at"],
                },
            )


async def background_watcher_loop() -> None:
    """Continuously poll NSE & BSE on POLL_INTERVAL_SECONDS."""
    interval = max(settings.POLL_INTERVAL_SECONDS, 60)
    logger.info(
        "Real-time watcher started | mode=%s | lookback=%sd | max_new=%s | interval=%ss",
        getattr(settings, "WATCH_MODE", "watchlist"),
        getattr(settings, "WATCH_LOOKBACK_DAYS", 7),
        getattr(settings, "MAX_NEW_PER_CYCLE", 5),
        interval,
    )

    await asyncio.sleep(3)

    while True:
        await run_pipeline_once()
        await asyncio.sleep(interval)