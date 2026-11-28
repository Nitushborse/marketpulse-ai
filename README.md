# MarketPulse AI — Real-Time Earnings Concall Intelligence Pipeline

An end-to-end, real-time pipeline that continuously watches **NSE** and **BSE** corporate disclosures for Indian earnings conference call ("concall") transcripts, extracts clean text from multi-page PDFs, generates grounded structured **JSON + Markdown** summaries via Map-Reduce LLM processing, persists results to **PostgreSQL**, and streams new summaries live over **WebSocket** and a **React** dashboard.

---

## Architecture

```text
[ 1. WATCH & INGEST ]       [ 2. EXTRACT ]           [ 3. SUMMARIZE ]            [ 4. SERVE & STREAM ]
NSE + BSE APIs          ->  PyMuPDF (sort=True)  ->  Chunking + Map-Reduce   ->  PostgreSQL + FastAPI
Session warmup, retries,    Header/footer strip,     Strict grounding prompt,    REST API + /ws/summaries
SHA-256 deduplication       OCR fallback             Validated JSON + Markdown   React + Tailwind + MUI UI
```

### Tracked Watchlist (10 Companies Across 7 Sectors)

| NSE Symbol | BSE Scrip Code | Sector |
| :--- | :--- | :--- |
| `HDFCBANK` | `500180` | Banking |
| `ICICIBANK` | `532174` | Banking |
| `TCS` | `532540` | IT Services |
| `INFY` | `500209` | IT Services |
| `RELIANCE` | `500325` | Conglomerate |
| `SUNPHARMA` | `524715` | Pharmaceuticals |
| `MARUTI` | `532500` | Automobiles |
| `BHARTIARTL` | `532454` | Telecom |
| `HINDUNILVR` | `500696` | FMCG |
| `LT` | `500510` | Infrastructure |

---

## Prerequisites

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm` (for building the React frontend)
- **Docker & Docker Compose** (for PostgreSQL 16 + pgAdmin)
- **LLM API Key** (any OpenAI-compatible provider such as Google Gemini, Groq, OpenRouter, or OpenAI)
- *(Optional)* **Tesseract OCR** (`sudo apt install tesseract-ocr`) for scanned PDF fallback

---

## Setup & One-Command Run

### 1. Clone and configure environment variables

```bash
git clone <your-repo-url>
cd marketpulse-ai
cp .env.example .env
```

Edit `.env` and set your `LLM_API_KEY` (and `LLM_BASE_URL` / `LLM_MODEL` if using a provider other than Gemini).

### 2. Install Python dependencies

```bash
uv sync
```

### 3. Bring up the entire pipeline in one command

```bash
uv run python run.py
```

`run.py` automatically:
1. Starts PostgreSQL via `docker compose up -d` (if port `5432` is not already open).
2. Runs Alembic database migrations (`alembic upgrade head`).
3. Installs and builds the React frontend (`frontend/dist`) if not already built.
4. Syncs any local summaries into PostgreSQL.
5. Starts FastAPI with the **10-minute real-time background watcher**, **REST API**, **WebSocket stream**, and **React UI** on `http://127.0.0.1:8000`.

### Access Points

- **Live Dashboard UI:** `http://127.0.0.1:8000/`
- **Swagger API Docs (Dark Mode):** `http://127.0.0.1:8000/docs`
- **WebSocket Feed:** `ws://127.0.0.1:8000/ws/summaries`
- **Health Checks:** `GET /api/health` and `GET /api/health/database`

---

## Verifying Real-Time Streaming & Backfill

### Subscribe to the WebSocket feed (downstream consumer test)

```bash
uv run websockets ws://127.0.0.1:8000/ws/summaries
```

Events emitted on `/ws/summaries`:
- `connected`: Handshake with active client count and watcher state.
- `pipeline_status`: Broadcasts when a scan cycle starts or finishes.
- `new_summary`: Full structured JSON + Markdown payload pushed immediately when a new transcript finishes summarization.

### Trigger on-demand historical backfill (Bonus)

Pull Q2 FY27 transcripts from the last 90 days without restarting the service:

```bash
curl -X POST "[http://127.0.0.1:8000/api/pipeline/trigger?lookback_days=90&max_items=10&mode=watchlist](http://127.0.0.1:8000/api/pipeline/trigger?lookback_days=90&max_items=10&mode=watchlist)"
```

*(You can also run individual stages via CLI: `scripts/ingest_all.py`, `scripts/extract_transcripts.py`, `scripts/summarize_transcripts.py`, and `scripts/sync_db.py`.)*

---

## Key Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/companies` | List tracked companies with summary counts and latest quarter |
| `GET` | `/api/companies/{symbol}/summaries` | List summaries for a specific company |
| `GET` | `/api/summaries` | List all processed summaries (supports `?symbol=` and `?search=`) |
| `GET` | `/api/summaries/{id}` | Full summary detail (structured JSON + Markdown + metadata) |
| `GET` | `/api/summaries/{id}/markdown` | Raw Markdown summary (`text/markdown`) |
| `GET` | `/api/pipeline/status` | Live watcher status, poll interval, and active WebSocket clients |
| `POST` | `/api/pipeline/trigger` | Trigger an immediate background scan (`watchlist` or `all` mode) |
| `WS` | `/ws/summaries` | Real-time WebSocket stream for newly generated summaries |

---

## Sample Outputs

The [`sample_outputs/`](./sample_outputs/) folder contains the raw extracted transcript (`transcript_raw.txt`), machine-readable `summary.json`, and human-readable `summary.md` for three companies across Banking, Conglomerate, and IT Services:
- `sample_outputs/HDFCBANK/`
- `sample_outputs/RELIANCE/`
- `sample_outputs/TCS/`

---

## Design Decisions & Trade-Offs

1. **Cross-Exchange Deduplication (ID + Content SHA-256):** Companies frequently file the exact same transcript PDF on both NSE and BSE with different filenames and announcement IDs. We deduplicate at two layers—announcement key (`EXCHANGE:ID`) before download, and streaming **SHA-256 content hash** before saving—preventing duplicate extraction and LLM calls.
2. **Handling Exchange Friction:** Both NSE and BSE reject bare HTTP clients. Each exchange client performs a session cookie warmup against the web portal before hitting the JSON endpoints, sends realistic browser headers, paces requests (`0.3s–0.5s`), validates `%PDF-` magic bytes to reject HTML error pages, writes atomically via `.tmp` files, and retries transient `401/403/429/5xx` errors with backoff.
3. **PDF Cleaning & OCR Fallback:** PyMuPDF (`pymupdf`) extracts text with `sort=True` to preserve reading order in multi-column layouts. Lines appearing in the top/bottom 2 lines of >=50% of pages and standalone page numbers are stripped automatically, speaker turns (`Name:`) are normalized onto clean paragraph breaks, and pages with <30 characters trigger a `pytesseract` OCR fallback.
4. **Long-Transcript Map-Reduce & Grounding:** Earnings transcripts routinely span 15–40+ pages (40K–100K+ characters). We split along paragraph boundaries with overlap (`35,000` chars / `1,000` overlap), run a **Map** step extracting strictly grounded facts per chunk, and run a **Reduce** step with `response_format={"type": "json_object"}` and Pydantic validation (plus 3 retries on malformed JSON). Markdown is rendered deterministically from the validated JSON so both formats never contradict each other.
5. **Schema Enhancements:** Alongside every required field in the assignment schema, we added four fields:
   - `management_tone` (`Bullish` / `Cautiously Optimistic` / `Neutral` / `Cautious` / `Bearish` / `Unknown`) for quick analyst sentiment triage.
   - `deduplication_key` for idempotent cross-stage tracking across manifest, filesystem, and PostgreSQL.
   - `model_used` and `generated_at` for auditability and reproducibility when swapping LLM providers.
6. **File-Backed Manifest + PostgreSQL:** Raw PDFs and extracted text stay on disk (`data/`) while relational metadata, JSON summaries, and Markdown live in PostgreSQL (`companies`, `announcements`, `transcripts`, `summaries`) for fast querying by the REST API.
7. **Polling Watcher Inside FastAPI `lifespan`:** Using an `asyncio` background task protected by an `asyncio.Lock` (with blocking scraping/LLM work offloaded via `asyncio.to_thread`) keeps deployment to a single process and one startup command instead of requiring Redis + Celery workers for a 10-company workload.

---

## Limitations & Known Issues

- **Link-Only Exchange Intimations:** Some companies occasionally file a 1-page cover letter PDF under the transcript disclosure category that only links to their investor-relations website instead of embedding the full transcript (for example, certain Maruti Suzuki filings). The summarizer faithfully reports empty metrics/Q&A rather than hallucinating, but it does not follow external links inside PDFs yet.
- **Polling Latency:** NSE and BSE do not offer public webhooks, so real-time detection relies on polling every 10 minutes (`POLL_INTERVAL_SECONDS=600`).
- **Free-Tier LLM Rate Limits:** Summarizing multiple 30-page transcripts back-to-back can hit free-tier RPM/RPD caps. We mitigate this with `4.2s` pacing between chunk calls, `HTTP 429` retry-after handling, and `MAX_NEW_PER_CYCLE` caps.
- **XBRL Parsing Not Yet Implemented:** Metadata is currently pulled from the NSE/BSE JSON announcement feeds and transcript headers rather than parsing the companion XBRL XML attachments.
- **No Persistent WebSocket Replay Queue:** Downstream WebSocket clients receive summaries broadcast while connected; disconnected clients should fetch missed items via `GET /api/summaries` upon reconnect.

---

## What I'd Do With More Time

- **Follow Link-Only PDFs & Audio-Only Filings:** Detect short (<1,500-char) cover-letter PDFs or audio-recording intimations, flag them as `AWAITING_TRANSCRIPT` in the UI, and optionally follow verified IR links or transcribe audio via Whisper.
- **XBRL Metadata Parser:** Parse the NSE/BSE XBRL attachments to extract exact fiscal quarter, event timestamp, and ISIN deterministically before LLM summarization.
- **Citation Anchoring:** Attach page numbers and verbatim quotes to every key metric and guidance item so analysts can click any claim in the UI and jump to the exact page of the PDF.
- **Distributed Workers & Event Bus:** Split ingestion, extraction, and summarization into Celery/Redis workers with Redis Pub/Sub backing WebSocket fan-out for multi-worker horizontal scaling and full-market (~2,000+ company) coverage.
- **Automated Evaluation Suite:** Add pytest integration tests with mocked exchange payloads and an LLM-as-a-judge faithfulness check to verify zero hallucination across prompt changes.