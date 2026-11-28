
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Transcript(Base):
    __tablename__ = "transcripts"

    __table_args__ = (
        UniqueConstraint(
            "sha256",
            name="uq_transcript_sha256",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    announcement_id: Mapped[int] = mapped_column(
        ForeignKey("announcements.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    quarter: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    financial_year: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    file_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    extracted_text_path: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    file_size_bytes: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    page_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    extraction_status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    announcement: Mapped["Announcement"] = relationship(
        back_populates="transcript",
    )

    summary: Mapped["Summary | None"] = relationship(
        back_populates="transcript",
        cascade="all, delete-orphan",
        uselist=False,
    )
