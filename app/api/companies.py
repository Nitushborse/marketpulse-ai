from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.database.session import get_db
from app.models.announcement import Announcement
from app.models.company import Company
from app.models.summary import Summary
from app.models.transcript import Transcript
from app.schemas.api import CompanyOut, SummaryListItem

router = APIRouter(prefix="/api/companies", tags=["Companies"])


@router.get("", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)) -> list[CompanyOut]:
    companies = db.scalars(
        select(Company)
        .options(
            joinedload(Company.announcements)
            .joinedload(Announcement.transcript)
            .joinedload(Transcript.summary)
        )
        .order_by(Company.symbol.asc())
    ).unique().all()

    results: list[CompanyOut] = []
    for company in companies:
        summaries: list[Summary] = [
            ann.transcript.summary
            for ann in company.announcements
            if ann.transcript and ann.transcript.summary
        ]
        summaries.sort(key=lambda s: s.created_at, reverse=True)
        latest = summaries[0] if summaries else None
        latest_quarter = (
            (latest.summary_json or {}).get("quarter") if latest else None
        )

        results.append(
            CompanyOut(
                id=company.id,
                name=company.name,
                symbol=company.symbol,
                exchange=company.exchange,
                sector=company.sector,
                summary_count=len(summaries),
                latest_quarter=latest_quarter,
                latest_summary_at=latest.created_at if latest else None,
            )
        )
    return results


@router.get("/{symbol}/summaries", response_model=list[SummaryListItem])
def list_company_summaries(
    symbol: str,
    db: Session = Depends(get_db),
) -> list[SummaryListItem]:
    clean_symbol = symbol.strip().upper()
    company = db.scalar(select(Company).where(Company.symbol == clean_symbol))
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{clean_symbol}' not found")

    rows = db.scalars(
        select(Summary)
        .join(Summary.transcript)
        .join(Transcript.announcement)
        .where(Announcement.company_id == company.id)
        .options(
            joinedload(Summary.transcript)
            .joinedload(Transcript.announcement)
            .joinedload(Announcement.company)
        )
        .order_by(desc(Summary.created_at))
    ).all()

    return [
        SummaryListItem(
            id=row.id,
            company_id=company.id,
            company_name=company.name,
            symbol=company.symbol,
            sector=company.sector,
            exchange=row.transcript.announcement.source,
            quarter=(row.summary_json or {}).get("quarter") or row.transcript.quarter or "Unknown",
            financial_year=row.transcript.financial_year,
            call_date=(row.summary_json or {}).get("call_date", ""),
            management_tone=(row.summary_json or {}).get("management_tone", "Unknown"),
            model_name=row.model_name,
            source_url=row.transcript.announcement.attachment_url
            or (row.summary_json or {}).get("source_url", ""),
            page_count=row.transcript.page_count,
            tldr=(row.summary_json or {}).get("tldr", []),
            created_at=row.created_at,
        )
        for row in rows
    ]