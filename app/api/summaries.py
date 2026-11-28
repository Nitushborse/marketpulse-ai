from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.database.session import get_db
from app.models.announcement import Announcement
from app.models.company import Company
from app.models.summary import Summary
from app.models.transcript import Transcript
from app.schemas.api import SummaryDetailOut, SummaryListItem

router = APIRouter(prefix="/api/summaries", tags=["Summaries"])


def _serialize_summary(row: Summary, include_body: bool = False):
    transcript = row.transcript
    announcement = transcript.announcement
    company = announcement.company
    s_json = row.summary_json or {}

    base = dict(
        id=row.id,
        company_id=company.id,
        company_name=company.name,
        symbol=company.symbol,
        sector=company.sector,
        exchange=announcement.source,
        quarter=s_json.get("quarter") or transcript.quarter or "Unknown",
        financial_year=transcript.financial_year,
        call_date=s_json.get("call_date", ""),
        management_tone=s_json.get("management_tone", "Unknown"),
        model_name=row.model_name,
        source_url=announcement.attachment_url or s_json.get("source_url", ""),
        page_count=transcript.page_count,
        tldr=s_json.get("tldr", []),
        created_at=row.created_at,
    )
    if include_body:
        return SummaryDetailOut(
            **base,
            summary_json=s_json,
            summary_markdown=row.summary_markdown,
        )
    return SummaryListItem(**base)


@router.get("", response_model=list[SummaryListItem])
def list_summaries(
    symbol: str | None = Query(default=None, description="Filter by NSE/BSE symbol"),
    search: str | None = Query(default=None, description="Search by company name or symbol"),
    db: Session = Depends(get_db),
) -> list[SummaryListItem]:
    stmt = (
        select(Summary)
        .join(Summary.transcript)
        .join(Transcript.announcement)
        .join(Announcement.company)
        .options(
            joinedload(Summary.transcript)
            .joinedload(Transcript.announcement)
            .joinedload(Announcement.company)
        )
        .order_by(desc(Summary.created_at))
    )

    if symbol:
        stmt = stmt.where(Company.symbol == symbol.strip().upper())

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            Company.name.ilike(term) | Company.symbol.ilike(term)
        )

    rows = db.scalars(stmt).all()
    return [_serialize_summary(row, include_body=False) for row in rows]


@router.get("/{summary_id}", response_model=SummaryDetailOut)
def get_summary_detail(
    summary_id: int,
    db: Session = Depends(get_db),
) -> SummaryDetailOut:
    row = db.scalar(
        select(Summary)
        .where(Summary.id == summary_id)
        .options(
            joinedload(Summary.transcript)
            .joinedload(Transcript.announcement)
            .joinedload(Announcement.company)
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Summary not found")

    return _serialize_summary(row, include_body=True)


@router.get("/{summary_id}/markdown", response_class=PlainTextResponse)
def get_summary_markdown(
    summary_id: int,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    row = db.scalar(select(Summary).where(Summary.id == summary_id))
    if not row:
        raise HTTPException(status_code=404, detail="Summary not found")
    return PlainTextResponse(content=row.summary_markdown, media_type="text/markdown")