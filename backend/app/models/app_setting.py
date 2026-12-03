from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import DEFAULT_SYSTEM_PROMPT
from app.core.database import Base
from app.models.enums import TranslationRegister, TranslationStyle


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AppSetting(Base):
    __tablename__ = "app_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_app_settings_singleton"),
        CheckConstraint("max_chars_per_line >= 20 AND max_chars_per_line <= 120", name="ck_max_chars"),
        CheckConstraint("batch_size >= 5 AND batch_size <= 100", name="ck_batch_size"),
        CheckConstraint("autosave_interval_seconds >= 3 AND autosave_interval_seconds <= 300", name="ck_autosave"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    default_source_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    default_target_language: Mapped[str] = mapped_column(String(16), nullable=False, default="fr")
    default_ai_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="gemini")
    default_translation_style: Mapped[TranslationStyle] = mapped_column(
        Enum(TranslationStyle, native_enum=False, length=32),
        nullable=False,
        default=TranslationStyle.NATURAL,
    )
    default_translation_register: Mapped[TranslationRegister] = mapped_column(
        Enum(TranslationRegister, native_enum=False, length=32),
        nullable=False,
        default=TranslationRegister.NEUTRAL,
    )
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default=DEFAULT_SYSTEM_PROMPT)
    max_chars_per_line: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    autosave_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
