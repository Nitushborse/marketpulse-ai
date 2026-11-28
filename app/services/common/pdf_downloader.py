import hashlib
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}


def safe_filename(url: str, fallback: str) -> str:
    """Create a filesystem-safe PDF filename."""
    filename = Path(urlparse(url).path).name
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)

    if not filename or not filename.lower().endswith(".pdf"):
        filename = f"{fallback}.pdf"

    return filename


def download_pdf(
    client: httpx.Client,
    announcement: dict,
    existing_hashes: dict[str, str],
) -> dict:
    """
    Download, validate, and SHA-256 deduplicate a PDF into data/documents/<exchange>/<company>/.
    """
    exchange = str(announcement["exchange"]).lower()
    identifier = str(
        announcement.get("symbol")
        or announcement.get("scrip_code")
        or "UNKNOWN"
    ).strip().upper()
    announcement_id = str(announcement.get("announcement_id") or "unknown")

    filename = safe_filename(announcement["attachment_url"], announcement_id)

    destination_dir = settings.DOCUMENTS_DIR / exchange / identifier
    destination_dir.mkdir(parents=True, exist_ok=True)

    destination = destination_dir / filename
    temporary_file = destination.with_name(destination.name + ".tmp")

    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            digest = hashlib.sha256()
            total_bytes = 0
            first_bytes = b""

            with client.stream(
                "GET",
                announcement["attachment_url"],
                follow_redirects=True,
            ) as response:
                response.raise_for_status()

                content_type = response.headers.get("content-type", "").lower()
                if "text/html" in content_type:
                    raise ValueError("Server returned HTML instead of PDF")

                with temporary_file.open("wb") as file:
                    for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        if len(first_bytes) < 5:
                            first_bytes += chunk[: 5 - len(first_bytes)]
                        file.write(chunk)
                        digest.update(chunk)
                        total_bytes += len(chunk)

            if not first_bytes.startswith(b"%PDF-"):
                raise ValueError("Downloaded attachment is not a valid PDF")
            if total_bytes == 0:
                raise ValueError("Empty PDF downloaded")

            content_hash = digest.hexdigest()

            if content_hash in existing_hashes:
                temporary_file.unlink(missing_ok=True)
                logger.info(
                    "Duplicate PDF detected | %s | existing=%s",
                    filename,
                    existing_hashes[content_hash],
                )
                return {
                    "status": "duplicate_content",
                    "path": None,
                    "sha256": content_hash,
                    "size": total_bytes,
                    "duplicate_of": existing_hashes[content_hash],
                }

            temporary_file.replace(destination)
            logger.info(
                "PDF downloaded | exchange=%s | file=%s | size=%s",
                exchange.upper(),
                destination,
                total_bytes,
            )
            return {
                "status": "downloaded",
                "path": destination,
                "sha256": content_hash,
                "size": total_bytes,
                "duplicate_of": None,
            }

        except httpx.HTTPStatusError as exc:
            temporary_file.unlink(missing_ok=True)
            status_code = exc.response.status_code
            if status_code == 404 or status_code not in RETRYABLE_STATUS_CODES or attempt == MAX_RETRIES:
                raise
            last_error = exc

        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            temporary_file.unlink(missing_ok=True)
            last_error = exc
            if attempt == MAX_RETRIES:
                raise

        except Exception:
            temporary_file.unlink(missing_ok=True)
            raise

        wait_seconds = attempt * 2
        logger.warning(
            "PDF download retry | attempt=%s/%s | wait=%ss",
            attempt,
            MAX_RETRIES,
            wait_seconds,
        )
        time.sleep(wait_seconds)

    raise RuntimeError(f"PDF download failed: {last_error}")