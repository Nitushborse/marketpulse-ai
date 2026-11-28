from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import INITIAL_COMPANIES, SCRIP_TO_SYMBOL, settings
from app.database.session import SessionLocal
from app.models.announcement import Announcement
from app.models.company import Company
from app.models.summary import Summary
from app.models.transcript import Transcript
from app.schemas.summary import ConcallSummary
from app.services.common.manifest import (
    calculate_sha256,
    load_latest_manifest_records,
)

from app.core.config import COMPANY_SECTORS

logger = logging.getLogger(__name__)


QUARTER_FY_RE = re.compile(r"(Q[1-4])\s*[-/]?\s*(FY\s*\d{2,4})", re.IGNORECASE)


def _parse_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None

    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    for fmt in (
        "%d-%b-%Y %H:%M:%S",
        "%d-%b-%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%b-%Y",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    return None


def _split_quarter_fy(raw_quarter: str | None) -> tuple[str | None, str | None]:
    if not raw_quarter:
        return None, None
    text = raw_quarter.strip()
    match = QUARTER_FY_RE.search(text)
    if match:
        quarter = match.group(1).upper()
        fy = re.sub(r"\s+", "", match.group(2).upper())
        return quarter[:30], fy[:20]
    return text[:30] or None, None


def _resolve_sha256(metadata: dict[str, Any], file_path: str, dedup_key: str) -> str:
    existing = str(metadata.get("content_sha256") or "").strip()
    if len(existing) == 64:
        return existing

    pdf = Path(file_path)
    if pdf.is_file():
        return calculate_sha256(pdf)

    return hashlib.sha256(dedup_key.encode("utf-8")).hexdigest()


def upsert_summary_to_db(
    db: Session,
    summary: ConcallSummary,
    markdown_text: str,
    metadata: dict[str, Any] | None = None,
) -> Summary:
    """
    Idempotently upsert Company -> Announcement -> Transcript -> Summary in PostgreSQL.
    """
    meta = metadata or {}

    symbol = (
        summary.nse_symbol
        or str(meta.get("symbol") or "")
        or SCRIP_TO_SYMBOL.get(summary.scrip_code, "")
        or summary.scrip_code
        or "UNKNOWN"
    ).strip().upper()
    exchange = (summary.source or str(meta.get("exchange") or "NSE")).strip().upper()
    company_name = (summary.company or str(meta.get("company_name") or symbol)).strip()

    # 1. Company
    company = db.scalar(select(Company).where(Company.symbol == symbol))
    if company is None:
        company = Company(
            name=company_name[:255],
            symbol=symbol[:50],
            exchange=exchange[:20],
            sector=COMPANY_SECTORS.get(symbol),
        )
        db.add(company)
        db.flush()
    else:
        if company_name and company.name != company_name[:255]:
            company.name = company_name[:255]
        if not company.sector and symbol in COMPANY_SECTORS:
            company.sector = COMPANY_SECTORS[symbol]

    # 2. Announcement
    dedup_key = summary.deduplication_key or str(meta.get("deduplication_key") or "")
    source_ann_id = str(
        meta.get("announcement_id")
        or (dedup_key.split(":", 1)[1] if ":" in dedup_key else dedup_key)
        or f"{symbol}_{summary.call_date}"
    ).strip()[:150]

    announcement = db.scalar(
        select(Announcement).where(
            Announcement.source == exchange[:20],
            Announcement.source_announcement_id == source_ann_id,
        )
    )
    subject = str(
        meta.get("subject")
        or meta.get("description")
        or f"{company_name} {summary.quarter} Earnings Call Transcript"
    ).strip()[:500]
    published_at = _parse_datetime(
        str(meta.get("announcement_date") or summary.call_date or "")
    )
    attachment_url = summary.source_url or str(meta.get("attachment_url") or "") or None

    if announcement is None:
        announcement = Announcement(
            company_id=company.id,
            source=exchange[:20],
            source_announcement_id=source_ann_id,
            subject=subject,
            document_type="CONCALL_TRANSCRIPT",
            announcement_url=attachment_url,
            attachment_url=attachment_url,
            published_at=published_at,
            status="SUMMARIZED",
        )
        db.add(announcement)
        db.flush()
    else:
        announcement.status = "SUMMARIZED"
        if attachment_url:
            announcement.attachment_url = attachment_url
        if published_at and not announcement.published_at:
            announcement.published_at = published_at

    # 3. Transcript
    file_path = str(
        meta.get("local_pdf_path")
        or meta.get("source_pdf")
        or attachment_url
        or f"data/documents/{exchange.lower()}/{symbol}/{source_ann_id}.pdf"
    )
    extracted_text_path = (
        str(meta.get("extracted_text_path"))
        if meta.get("extracted_text_path")
        else None
    )
    sha256 = _resolve_sha256(meta, file_path, dedup_key or source_ann_id)
    quarter, financial_year = _split_quarter_fy(summary.quarter)

    transcript = db.scalar(
        select(Transcript).where(
            (Transcript.announcement_id == announcement.id)
            | (Transcript.sha256 == sha256)
        )
    )
    file_size = meta.get("file_size_bytes")
    if file_size is None and Path(file_path).is_file():
        file_size = Path(file_path).stat().st_size

    if transcript is None:
        transcript = Transcript(
            announcement_id=announcement.id,
            quarter=quarter,
            financial_year=financial_year,
            file_path=file_path,
            extracted_text_path=extracted_text_path,
            sha256=sha256,
            file_size_bytes=int(file_size) if file_size is not None else None,
            page_count=int(meta["page_count"]) if meta.get("page_count") else None,
            extraction_status="COMPLETED",
        )
        db.add(transcript)
        db.flush()
    else:
        transcript.quarter = quarter or transcript.quarter
        transcript.financial_year = financial_year or transcript.financial_year
        transcript.extracted_text_path = extracted_text_path or transcript.extracted_text_path
        transcript.extraction_status = "COMPLETED"

    # 4. Summary
    summary_payload = summary.model_dump(mode="json")
    model_name = (summary.model_used or settings.LLM_MODEL or "unknown")[:100]

    db_summary = db.scalar(
        select(Summary).where(Summary.transcript_id == transcript.id)
    )
    if db_summary is None:
        db_summary = Summary(
            transcript_id=transcript.id,
            model_name=model_name,
            summary_json=summary_payload,
            summary_markdown=markdown_text,
            status="COMPLETED",
        )
        db.add(db_summary)
    else:
        db_summary.model_name = model_name
        db_summary.summary_json = summary_payload
        db_summary.summary_markdown = markdown_text
        db_summary.status = "COMPLETED"

    db.commit()
    db.refresh(db_summary)
    logger.info(
        "Synced summary to PostgreSQL | company=%s | transcript_id=%s | summary_id=%s",
        symbol,
        transcript.id,
        db_summary.id,
    )
    return db_summary


def persist_summary_safely(
    summary: ConcallSummary,
    markdown_text: str,
    metadata: dict[str, Any] | None = None,
) -> int | None:
    """Open a DB session, upsert the summary, and return summary.id."""
    db = SessionLocal()
    try:
        record = upsert_summary_to_db(db, summary, markdown_text, metadata)
        return record.id
    except Exception:
        db.rollback()
        logger.exception("PostgreSQL sync failed for %s", summary.deduplication_key)
        raise
    finally:
        db.close()


def sync_all_local_summaries_to_db() -> dict[str, int]:
    """Backfill all existing JSON + MD summaries in data/summaries/ into PostgreSQL."""
    manifest_records = load_latest_manifest_records()
    stats = {"found": 0, "synced": 0, "failed": 0}

    if not settings.SUMMARIES_DIR.exists():
        return stats

    json_files = sorted(settings.SUMMARIES_DIR.rglob("*.json"))
    stats["found"] = len(json_files)

    for json_path in json_files:
        try:
            summary = ConcallSummary.model_validate_json(
                json_path.read_text(encoding="utf-8")
            )
            md_path = json_path.with_suffix(".md")
            markdown_text = (
                md_path.read_text(encoding="utf-8") if md_path.is_file() else ""
            )

            meta = dict(manifest_records.get(summary.deduplication_key, {}))
            if not meta and summary.nse_symbol in INITIAL_COMPANIES:
                meta["scrip_code"] = INITIAL_COMPANIES[summary.nse_symbol]

            persist_summary_safely(summary, markdown_text, meta)
            stats["synced"] += 1
        except Exception as exc:
            logger.exception("Failed syncing %s to DB: %s", json_path, exc)
            stats["failed"] += 1

    return stats