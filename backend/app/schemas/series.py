from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import TranslationRegister, TranslationStyle
from app.schemas.project import ProjectRead


class SeriesCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    source_language: str = Field(default="en", min_length=2, max_length=16)
    target_language: str = Field(default="fr", min_length=2, max_length=16)
    translation_style: TranslationStyle = TranslationStyle.NATURAL
    translation_register: TranslationRegister = TranslationRegister.NEUTRAL
    translation_bible: str = Field(default="", max_length=12000)
    library_folder: str | None = Field(default=None, max_length=512)


class SeriesUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    source_language: str | None = Field(default=None, min_length=2, max_length=16)
    target_language: str | None = Field(default=None, min_length=2, max_length=16)
    translation_style: TranslationStyle | None = None
    translation_register: TranslationRegister | None = None
    translation_bible: str | None = Field(default=None, max_length=12000)


class SeriesRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    source_language: str
    target_language: str
    translation_style: TranslationStyle
    translation_register: TranslationRegister
    translation_bible: str = ""
    library_folder: str | None = None
    episode_count: int = 0
    completed_episodes: int = 0
    total_cues: int = 0
    translated_cues: int = 0
    created_at: datetime
    updated_at: datetime


class SeriesDetailRead(SeriesRead):
    episodes: list[ProjectRead] = Field(default_factory=list)


class SeriesTranslateRequest(BaseModel):
    mode: Literal["resume", "all"] = "resume"
    model: str | None = Field(default=None, min_length=1, max_length=128)
    use_two_pass: bool = True
    episode_ids: list[uuid.UUID] | None = None


class SeriesTranslateResponse(BaseModel):
    series_id: uuid.UUID
    queued_count: int
    skipped_count: int
    job_ids: list[uuid.UUID] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)


class SeriesBibleGenerateRequest(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=128)
    episode_id: uuid.UUID | None = None


class SeriesBatchUploadResponse(BaseModel):
    series: SeriesDetailRead
    imported_count: int
    warnings: list[str] = Field(default_factory=list)
