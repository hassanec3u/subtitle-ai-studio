from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import TranslationRegister, TranslationStyle
from app.models.project import utcnow

if TYPE_CHECKING:
    from app.models.project import Project


class Series(Base):
    """Centralized folder/collection grouping multiple episodes with a shared Translation Bible."""

    __tablename__ = "series"
    __table_args__ = (Index("ix_series_updated_at", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    target_language: Mapped[str] = mapped_column(String(16), nullable=False, default="fr")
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
    library_folder: Mapped[str | None] = mapped_column(String(512), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    episodes: Mapped[list[Project]] = relationship(
        "Project",
        back_populates="series",
        order_by="Project.episode_number.asc().nulls_last(), Project.created_at.asc()",
    )
