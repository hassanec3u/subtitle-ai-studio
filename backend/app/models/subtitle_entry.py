from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ReviewStatus

if TYPE_CHECKING:
    from app.models.project import Project


class SubtitleEntry(Base):
    """Represents a single subtitle cue.

    `start_time` and `end_time` are stored in integer milliseconds for exact
    chronological ordering, validation, and synchronization with the video player.
    """

    __tablename__ = "subtitle_entries"
    __table_args__ = (
        UniqueConstraint("project_id", "sequence_number", name="uq_subtitle_project_seq"),
        CheckConstraint("sequence_number >= 1", name="ck_subtitle_seq_positive"),
        CheckConstraint("start_time >= 0", name="ck_subtitle_start_non_negative"),
        CheckConstraint("end_time >= start_time", name="ck_subtitle_end_gte_start"),
        Index("ix_subtitle_entries_project_id", "project_id"),
        Index("ix_subtitle_entries_project_time", "project_id", "start_time"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[int] = mapped_column(Integer, nullable=False)
    end_time: Mapped[int] = mapped_column(Integer, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    review_status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, native_enum=False, length=32),
        nullable=False,
        default=ReviewStatus.UNTRANSLATED,
    )

    project: Mapped[Project] = relationship("Project", back_populates="subtitles")
