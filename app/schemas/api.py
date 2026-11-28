from datetime import datetime
from typing import Any

from pydantic import BaseModel


class CompanyOut(BaseModel):
    id: int
    name: str
    symbol: str
    exchange: str
    sector: str | None = None
    summary_count: int = 0
    latest_quarter: str | None = None
    latest_summary_at: datetime | None = None


class SummaryListItem(BaseModel):
    id: int
    company_id: int
    company_name: str
    symbol: str
    sector: str | None = None
    exchange: str
    quarter: str
    financial_year: str | None = None
    call_date: str
    management_tone: str
    model_name: str
    source_url: str
    page_count: int | None = None
    tldr: list[str]
    created_at: datetime


class SummaryDetailOut(SummaryListItem):
    summary_json: dict[str, Any]
    summary_markdown: str


class PipelineStatusOut(BaseModel):
    running: bool
    poll_interval_seconds: int
    active_ws_clients: int
    last_run_at: str | None = None
    last_result: dict[str, Any] | None = None
    last_error: str | None = None