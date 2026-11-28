from collections import Counter
import json
import logging
import re
from pathlib import Path

import pymupdf

from app.core.config import settings

logger = logging.getLogger(__name__)

PAGE_NUM_RE = re.compile(r"^\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*$", re.IGNORECASE)
SPEAKER_RE = re.compile(r"^([A-Z][A-Za-z.\s-]{1,40}):\s+")


def strip_repeated_headers_footers(raw_pages: list[str]) -> list[str]:
    """Remove lines repeating at top/bottom of >=50% of pages and standalone page numbers."""
    if len(raw_pages) < 3:
        return raw_pages

    top_counter: Counter[str] = Counter()
    bottom_counter: Counter[str] = Counter()
    split_pages: list[list[str]] = []

    for page_text in raw_pages:
        lines = [line.strip() for line in page_text.splitlines() if line.strip()]
        split_pages.append(lines)
        for line in lines[:2]:
            top_counter[line] += 1
        for line in lines[-2:]:
            bottom_counter[line] += 1

    threshold = len(raw_pages) * 0.5
    repeated = {
        line
        for line, count in (top_counter + bottom_counter).items()
        if count >= threshold and len(line) < 120
    }

    cleaned_pages: list[str] = []
    for lines in split_pages:
        kept = [
            line
            for line in lines
            if line not in repeated and not PAGE_NUM_RE.match(line)
        ]
        cleaned_pages.append("\n".join(kept))

    return cleaned_pages


def clean_text(text: str) -> str:
    """Normalize whitespace, hyphenation, and speaker turn boundaries."""
    text = text.replace("\x00", " ").replace("\u00a0", " ")
    text = re.sub(r"-\n([a-z])", r"\1", text)

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            lines.append("")
            continue
        if SPEAKER_RE.match(line):
            lines.append("")
        lines.append(line)

    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_with_ocr(page: pymupdf.Page) -> str:
    """OCR fallback for scanned PDF pages."""
    try:
        from PIL import Image
        import pytesseract

        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
        image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
        return pytesseract.image_to_string(image, lang="eng")
    except Exception:
        logger.exception("OCR failed | page=%s", page.number + 1)
        return ""


def extract_pdf(
    pdf_path: Path,
    metadata: dict,
    force: bool = False,
) -> dict:
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)

    exchange = str(metadata["exchange"]).lower()
    identifier = str(
        metadata.get("symbol") or metadata.get("scrip_code") or "UNKNOWN"
    ).strip().upper()

    output_dir = settings.EXTRACTED_DIR / exchange / identifier
    output_dir.mkdir(parents=True, exist_ok=True)

    announcement_id = str(metadata.get("announcement_id") or pdf_path.stem)
    dedup_key = str(
        metadata.get("deduplication_key") or f"{exchange.upper()}:{announcement_id}"
    )

    text_path = output_dir / f"{announcement_id}.txt"
    json_path = output_dir / f"{announcement_id}.json"

    if text_path.exists() and json_path.exists() and not force:
        logger.info("Extraction already exists | %s", pdf_path.name)
        return {
            "status": "already_extracted",
            "text_path": str(text_path),
            "json_path": str(json_path),
        }

    raw_pages: list[str] = []
    ocr_pages = 0

    with pymupdf.open(pdf_path) as document:
        page_count = len(document)
        for page in document:
            text = page.get_text("text", sort=True).strip()
            if len(text) < 30:
                ocr_text = extract_with_ocr(page)
                if len(ocr_text.strip()) > len(text):
                    text = ocr_text
                    ocr_pages += 1
            raw_pages.append(text)

    stripped_pages = strip_repeated_headers_footers(raw_pages)

    pages = []
    total_characters = 0
    for idx, page_text in enumerate(stripped_pages, start=1):
        cleaned_page = clean_text(page_text)
        total_characters += len(cleaned_page)
        pages.append({"page_number": idx, "text": cleaned_page})

    if total_characters == 0:
        raise ValueError(f"No text could be extracted from {pdf_path.name}")

    full_clean_text = "\n\n".join(p["text"] for p in pages if p["text"])
    paged_text = "\n\n".join(
        f"--- PAGE {p['page_number']} ---\n{p['text']}" for p in pages
    )

    result = {
        "deduplication_key": dedup_key,
        "exchange": str(metadata["exchange"]).upper(),
        "announcement_id": announcement_id,
        "company_name": metadata.get("company_name") or "",
        "symbol": metadata.get("symbol") or "",
        "scrip_code": str(metadata.get("scrip_code") or ""),
        "announcement_date": metadata.get("announcement_date") or "",
        "attachment_url": metadata.get("attachment_url") or "",
        "source_pdf": str(pdf_path),
        "page_count": page_count,
        "character_count": total_characters,
        "ocr_pages": ocr_pages,
        "extraction_status": "completed",
        "clean_text": full_clean_text,
        "pages": pages,
    }

    text_path.write_text(paged_text, encoding="utf-8")
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    logger.info(
        "PDF extraction completed | file=%s | pages=%s | chars=%s | ocr_pages=%s",
        pdf_path.name,
        page_count,
        total_characters,
        ocr_pages,
    )
    return {
        "status": "completed",
        "text_path": str(text_path),
        "json_path": str(json_path),
        "page_count": page_count,
        "character_count": total_characters,
        "ocr_pages": ocr_pages,
    }