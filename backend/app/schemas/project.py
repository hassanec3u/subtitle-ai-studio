from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ProjectSourceType,
    ProjectStatus,
    TranslationRegister,
    TranslationStyle,
)


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    source_file: str = Field(..., min_length=1, max_length=512)
    source_type: ProjectSourceType = ProjectSourceType.SRT
    source_language: str = Field(default="en", min_length=2, max_length=16)
    target_language: str = Field(default="fr", min_length=2, max_length=16)
    ai_provider: str = Field(default="gemini", min_length=2, max_length=64)
    translation_style: TranslationStyle = TranslationStyle.NATURAL
    translation_register: TranslationRegister = TranslationRegister.NEUTRAL


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    source_language: str | None = Field(default=None, min_length=2, max_length=16)
    target_language: str | None = Field(default=None, min_length=2, max_length=16)
    ai_provider: str | None = Field(default=None, min_length=2, max_length=64)
    translation_style: TranslationStyle | None = None
    translation_register: TranslationRegister | None = None
    translation_bible: str | None = Field(default=None, max_length=12000)


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    source_file: str
    source_type: ProjectSourceType
    source_language: str
    target_language: str
    ai_provider: str
    translation_style: TranslationStyle
    translation_register: TranslationRegister
    translation_bible: str = ""
    status: ProjectStatus
    subtitle_count: int = 0
    translated_count: int = 0
    created_at: datetime
    updated_at: datetime
