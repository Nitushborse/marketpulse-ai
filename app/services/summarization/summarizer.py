import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from app.core.config import INITIAL_COMPANIES, SCRIP_TO_SYMBOL, settings
from app.schemas.summary import ConcallSummary
from app.services.common.db_sync import persist_summary_safely
from app.services.common.manifest import load_latest_manifest_records, save_manifest
from app.services.summarization.chunker import chunk_transcript
from app.services.summarization.markdown_renderer import render_summary_markdown
from app.services.summarization.prompts import (
    MAP_SYSTEM_PROMPT,
    REDUCE_SYSTEM_PROMPT,
    SCHEMA_TEMPLATE,
)

logger = logging.getLogger(__name__)


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _safe_filename(key: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", key)


def _call_llm(
    client: httpx.Client,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
) -> str:
    if not settings.LLM_API_KEY:
        raise RuntimeError(
            "LLM_API_KEY is missing. Add LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL to your .env file."
        )

    url = f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": settings.LLM_MODEL,
        "temperature": 0.1,
        "max_tokens": 8192,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_error: Exception | None = None
    for attempt in range(1, settings.LLM_MAX_RETRIES + 1):
        try:
            response = client.post(url, headers=headers, json=payload)

            if response.status_code == 429:
                # Respect Retry-After header; default to 15s * attempt for per-minute quotas
                retry_after = float(response.headers.get("retry-after", 15 * attempt))
                logger.warning(
                    "LLM rate limited (HTTP 429, attempt %s/%s). Sleeping %.1fs...",
                    attempt,
                    settings.LLM_MAX_RETRIES,
                    retry_after,
                )
                time.sleep(retry_after)
                continue

            if response.status_code in (500, 502, 503, 504):
                wait_s = float(response.headers.get("retry-after", 2 ** attempt))
                logger.warning(
                    "LLM transient HTTP %s (attempt %s/%s). Retrying in %.1fs...",
                    response.status_code,
                    attempt,
                    settings.LLM_MAX_RETRIES,
                    wait_s,
                )
                time.sleep(wait_s)
                continue

            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]

        except (httpx.HTTPError, KeyError, IndexError) as exc:
            last_error = exc
            wait_s = 2 ** attempt
            logger.warning(
                "LLM call failed (attempt %s/%s): %s. Retrying in %ss...",
                attempt,
                settings.LLM_MAX_RETRIES,
                exc,
                wait_s,
            )
            time.sleep(wait_s)

    raise RuntimeError(
        f"LLM request failed after {settings.LLM_MAX_RETRIES} attempts: {last_error}"
    )


def _extract_text_from_payload(payload: dict[str, Any], extracted_path: Path) -> str:
    """Support both new clean_text JSON and legacy pages-list JSON."""
    if payload.get("clean_text"):
        return str(payload["clean_text"])

    pages = payload.get("pages")
    if isinstance(pages, list) and pages:
        joined = "\n\n".join(
            str(page.get("text", "")).strip()
            for page in pages
            if isinstance(page, dict) and page.get("text")
        )
        if joined.strip():
            return joined

    sibling_txt = extracted_path.with_suffix(".txt")
    if sibling_txt.is_file():
        return sibling_txt.read_text(encoding="utf-8")

    return ""


def _build_manifest_lookup() -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for dedup_key, record in load_latest_manifest_records().items():
        lookup[dedup_key] = record
        ann_id = str(record.get("announcement_id") or "")
        if ann_id:
            lookup[ann_id] = record
        json_path = record.get("extracted_json_path")
        if json_path:
            lookup[str(Path(json_path).resolve())] = record
    return lookup


def _load_extracted_item(
    extracted_path: Path,
    manifest_lookup: dict[str, dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    resolved_str = str(extracted_path.resolve())
    stem = extracted_path.stem

    if extracted_path.suffix.lower() == ".json":
        payload = json.loads(extracted_path.read_text(encoding="utf-8"))
        text = _extract_text_from_payload(payload, extracted_path)
        dedup_key = str(
            payload.get("deduplication_key")
            or f"{str(payload.get('exchange', 'NSE')).upper()}:{payload.get('announcement_id', stem)}"
        )
        manifest_meta = (
            manifest_lookup.get(dedup_key)
            or manifest_lookup.get(resolved_str)
            or manifest_lookup.get(stem)
            or {}
        )
        meta = {**manifest_meta, **payload, "deduplication_key": dedup_key}
    else:
        text = extracted_path.read_text(encoding="utf-8")
        manifest_meta = manifest_lookup.get(stem, {})
        meta = dict(manifest_meta)
        meta.setdefault("deduplication_key", f"UNKNOWN:{stem}")

    symbol = str(meta.get("symbol") or "").strip().upper()
    scrip_code = str(meta.get("scrip_code") or "").strip()
    if not symbol and scrip_code in SCRIP_TO_SYMBOL:
        symbol = SCRIP_TO_SYMBOL[scrip_code]
    if not scrip_code and symbol in INITIAL_COMPANIES:
        scrip_code = INITIAL_COMPANIES[symbol]

    meta["symbol"] = symbol
    meta["scrip_code"] = scrip_code
    return text, meta


def summarize_transcript_text(
    clean_text: str,
    metadata: dict[str, Any],
    force: bool = False,
) -> tuple[ConcallSummary, Path, Path]:
    """Run Map-Reduce summarization, save JSON + MD under data/summaries/, and sync to PostgreSQL."""
    settings.ensure_data_dirs()

    dedup_key = str(metadata.get("deduplication_key") or "unknown")
    nse_symbol = str(metadata.get("symbol") or "").strip().upper()
    scrip_code = str(metadata.get("scrip_code") or "").strip()
    company_name = str(
        metadata.get("company_name") or nse_symbol or scrip_code or "Unknown Company"
    ).strip()
    source = str(metadata.get("exchange") or "NSE").strip().upper()
    source_url = str(
        metadata.get("attachment_url") or metadata.get("source_url") or ""
    ).strip()
    call_date = str(metadata.get("announcement_date") or "").strip()

    folder_key = nse_symbol or scrip_code or "UNKNOWN"
    safe_key = _safe_filename(dedup_key)

    out_dir = settings.SUMMARIES_DIR / folder_key
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{safe_key}.json"
    md_path = out_dir / f"{safe_key}.md"

    if not force and json_path.exists() and md_path.exists():
        logger.info("Summary already exists, skipping | %s", json_path)
        existing = ConcallSummary.model_validate_json(
            json_path.read_text(encoding="utf-8")
        )
        return existing, json_path, md_path

    if len(clean_text.strip()) < 200:
        raise ValueError(
            f"Transcript {dedup_key} has insufficient extracted text (<200 chars)."
        )

    chunks = chunk_transcript(
        clean_text,
        chunk_size=settings.CHUNK_SIZE_CHARS,
        overlap=settings.CHUNK_OVERLAP_CHARS,
    )
    logger.info(
        "Summarizing %s (%s) | chars=%s | chunks=%s",
        company_name,
        dedup_key,
        len(clean_text),
        len(chunks),
    )

    summary: ConcallSummary | None = None

    with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
        # Step 1: MAP
        chunk_notes: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            logger.info("Map step | %s | chunk %s/%s", safe_key, idx, len(chunks))
            user_prompt = (
                f"Company: {company_name} (NSE: {nse_symbol or 'N/A'}, BSE: {scrip_code or 'N/A'})\n"
                f"Chunk {idx} of {len(chunks)}:\n\n{chunk}"
            )
            note = _call_llm(client, MAP_SYSTEM_PROMPT, user_prompt, json_mode=False)
            chunk_notes.append(f"### Chunk {idx} Notes\n{note.strip()}")
            # Pace requests to stay safely under free-tier 15 RPM limits
            time.sleep(4.2)

        # Step 2: REDUCE (with retry on malformed JSON)
        combined_notes = "\n\n".join(chunk_notes)
        reduce_prompt = (
            f"Metadata:\n"
            f"- company: {company_name}\n"
            f"- nse_symbol: {nse_symbol}\n"
            f"- scrip_code: {scrip_code}\n"
            f"- call_date: {call_date}\n"
            f"- source: {source}\n"
            f"- source_url: {source_url}\n\n"
            f"Required JSON Schema:\n{SCHEMA_TEMPLATE}\n\n"
            f"Extracted Transcript Notes:\n{combined_notes}"
        )

        last_parse_err: Exception | None = None
        for parse_attempt in range(1, 4):
            logger.info("Reduce step | %s | attempt %s/3", safe_key, parse_attempt)
            raw_output = _call_llm(
                client,
                REDUCE_SYSTEM_PROMPT,
                reduce_prompt,
                json_mode=True,
            )
            try:
                candidate = json.loads(_strip_json_fences(raw_output))
                candidate["company"] = candidate.get("company") or company_name
                candidate["nse_symbol"] = nse_symbol or candidate.get("nse_symbol", "")
                candidate["scrip_code"] = scrip_code or candidate.get("scrip_code", "")
                candidate["source"] = source
                candidate["source_url"] = source_url
                candidate["call_date"] = candidate.get("call_date") or call_date
                candidate["deduplication_key"] = dedup_key
                candidate["model_used"] = settings.LLM_MODEL
                summary = ConcallSummary.model_validate(candidate)
                break
            except (json.JSONDecodeError, ValidationError) as exc:
                last_parse_err = exc
                logger.warning(
                    "Invalid JSON from LLM on %s (attempt %s/3): %s",
                    safe_key,
                    parse_attempt,
                    exc,
                )
                time.sleep(4.2)

    if summary is None:
        raise ValueError(
            f"Reduce step produced invalid JSON after 3 attempts: {last_parse_err}"
        )

    markdown_text = render_summary_markdown(summary)

    # Atomic file writes
    tmp_json = json_path.with_suffix(".json.tmp")
    tmp_md = md_path.with_suffix(".md.tmp")
    tmp_json.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
    tmp_md.write_text(markdown_text, encoding="utf-8")
    tmp_json.replace(json_path)
    tmp_md.replace(md_path)

    # Update shared manifest
    save_manifest({
        "deduplication_key": dedup_key,
        "summarization_status": "completed",
        "summary_json_path": str(json_path),
        "summary_md_path": str(md_path),
    })

    # Persist to PostgreSQL
    persist_summary_safely(summary, markdown_text, metadata)

    logger.info(
        "Saved summary (files + PostgreSQL) | json=%s | md=%s",
        json_path,
        md_path,
    )
    return summary, json_path, md_path


def run_summarization_batch(
    symbol: str | None = None,
    force: bool = False,
) -> tuple[dict[str, int], list[ConcallSummary]]:
    """
    Summarize extracted transcripts under data/extracted/.
    Pass symbol='HDFCBANK' to process only a single company.
    """
    settings.ensure_data_dirs()
    manifest_lookup = _build_manifest_lookup()

    stats = {
        "discovered": 0,
        "summarized": 0,
        "skipped": 0,
        "failed": 0,
    }
    newly_created: list[ConcallSummary] = []

    if not settings.EXTRACTED_DIR.exists():
        logger.warning("Extracted directory does not exist: %s", settings.EXTRACTED_DIR)
        return stats, newly_created

    json_files = sorted(settings.EXTRACTED_DIR.rglob("*.json"))
    json_stems = {(p.parent, p.stem) for p in json_files}
    txt_files = [
        p
        for p in sorted(settings.EXTRACTED_DIR.rglob("*.txt"))
        if (p.parent, p.stem) not in json_stems
    ]
    targets = json_files + txt_files

    if symbol:
        target_sym = symbol.strip().upper()
        targets = [
            p for p in targets if target_sym in [part.upper() for part in p.parts]
        ]

    stats["discovered"] = len(targets)

    for extracted_path in targets:
        try:
            clean_text, metadata = _load_extracted_item(extracted_path, manifest_lookup)
            dedup_key = str(metadata.get("deduplication_key") or extracted_path.stem)
            folder_key = (
                str(metadata.get("symbol") or metadata.get("scrip_code") or "UNKNOWN")
                .strip()
                .upper()
            )
            existing_json = (
                settings.SUMMARIES_DIR / folder_key / f"{_safe_filename(dedup_key)}.json"
            )

            if not force and existing_json.exists():
                stats["skipped"] += 1
                continue

            summary, _, _ = summarize_transcript_text(
                clean_text=clean_text,
                metadata=metadata,
                force=force,
            )
            newly_created.append(summary)
            stats["summarized"] += 1

        except Exception as exc:
            logger.exception("Failed to summarize %s: %s", extracted_path, exc)
            stats["failed"] += 1

    logger.info("Summarization batch completed: %s", stats)
    return stats, newly_created