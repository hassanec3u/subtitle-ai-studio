from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TranslationRegister, TranslationStyle


class AppSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    default_source_language: str
    default_target_language: str
    default_ai_provider: str
    default_translation_style: TranslationStyle
    default_translation_register: TranslationRegister
    system_prompt: str
    max_chars_per_line: int
    batch_size: int
    autosave_interval_seconds: int
    updated_at: datetime


class AppSettingUpdate(BaseModel):
    default_source_language: str | None = Field(default=None, min_length=2, max_length=16)
    default_target_language: str | None = Field(default=None, min_length=2, max_length=16)
    default_ai_provider: str | None = Field(default=None, min_length=2, max_length=64)
    default_translation_style: TranslationStyle | None = None
    default_translation_register: TranslationRegister | None = None
    system_prompt: str | None = Field(default=None, min_length=20, max_length=8000)
    max_chars_per_line: int | None = Field(default=None, ge=20, le=120)
    batch_size: int | None = Field(default=None, ge=5, le=100)
    autosave_interval_seconds: int | None = Field(default=None, ge=3, le=300)
