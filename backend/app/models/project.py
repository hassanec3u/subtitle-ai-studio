from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    ProjectSourceType,
    ProjectStatus,
    TranslationRegister,
    TranslationStyle,
)

if TYPE_CHECKING:
    from app.models.processing_job import ProcessingJob
    from app.models.series import Series
    from app.models.subtitle_entry import SubtitleEntry


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_status", "status"),
        Index("ix_projects_updated_at", "updated_at"),
        Index("ix_projects_series_id", "series_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    series_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("series.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    episode_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    external_media_path: Mapped[str | None] = mapped_column(String(1024), nullable=True, default=None)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_file: Mapped[str] = mapped_column(String(512), nullable=False)
    source_type: Mapped[ProjectSourceType] = mapped_column(
        Enum(ProjectSourceType, native_enum=False, length=32),
        nullable=False,
        default=ProjectSourceType.SRT,
    )
    source_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    target_language: Mapped[str] = mapped_column(String(16), nullable=False, default="fr")
    ai_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="openai")
    translation_style: Mapped[TranslationStyle] = mapped_column(
        Enum(TranslationStyle, native_enum=False, length=32),
        nullable=False,
        default=TranslationStyle.NATURAL,
    )
    translation_register: Mapped[TranslationRegister] = mapped_column(
        Enum(TranslationRegister, native_enum=False, length=32),
        nullable=False,
        default=TranslationRegister.NEUTRAL,
    )
    translation_bible: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus, native_enum=False, length=32),
        nullable=False,
        default=ProjectStatus.PENDING,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    series: Mapped[Series | None] = relationship("Series", back_populates="episodes")
    subtitles: Mapped[list[SubtitleEntry]] = relationship(
        "SubtitleEntry",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="SubtitleEntry.sequence_number",
    )
    jobs: Mapped[list[ProcessingJob]] = relationship(
        "ProcessingJob",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProcessingJob.created_at.desc()",
    )
