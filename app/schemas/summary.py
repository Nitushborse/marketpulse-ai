from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class SegmentPerformance(BaseModel):
    segment: str
    notes: str


class KeyMetric(BaseModel):
    metric: str
    value: str
    context: str


class NotableQA(BaseModel):
    question: str
    answer: str
    asked_by: str = "Analyst"


class ConcallSummary(BaseModel):
    """Structured earnings concall summary matching the assignment output schema."""

    company: str
    scrip_code: str = ""
    nse_symbol: str = ""
    quarter: str = "Unknown"
    call_date: str = ""
    source: str
    source_url: str = ""
    tldr: list[str] = Field(default_factory=list)
    management_commentary: list[str] = Field(default_factory=list)
    guidance: list[str] = Field(default_factory=list)
    segment_performance: list[SegmentPerformance] = Field(default_factory=list)
    key_metrics: list[KeyMetric] = Field(default_factory=list)
    notable_qa: list[NotableQA] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)

    # Bonus & pipeline metadata
    management_tone: Literal[
        "Bullish",
        "Cautiously Optimistic",
        "Neutral",
        "Cautious",
        "Bearish",
        "Unknown",
    ] = "Unknown"
    deduplication_key: str = ""
    model_used: str = ""
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )