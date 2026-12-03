from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ReviewStatus
from app.schemas.project import ProjectRead


class SubtitleEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    sequence_number: int
    start_time: int
    end_time: int
    start_timecode: str
    end_timecode: str
    duration_ms: int
    original_text: str
    translated_text: str
    review_status: ReviewStatus
    has_overlap: bool = False
    max_line_length: int = 0
    chars_per_second: float = 0.0


class SubtitleStats(BaseModel):
    total_cues: int
    translated_cues: int
    needs_review_cues: int
    approved_cues: int
    overlap_count: int
    long_line_count: int
    empty_original_count: int
    total_duration_ms: int
    max_chars_threshold: int


class SubtitleListResponse(BaseModel):
    project: ProjectRead
    stats: SubtitleStats
    items: list[SubtitleEntryRead]
    filtered_count: int


class SubtitleEntryCreate(BaseModel):
    original_text: str = Field(default="", max_length=2000)
    translated_text: str = Field(default="", max_length=2000)
    start_time: int | None = Field(default=None, ge=0)
    end_time: int | None = Field(default=None, ge=0)
    start_timecode: str | None = Field(default=None, max_length=32)
    end_timecode: str | None = Field(default=None, max_length=32)
    review_status: ReviewStatus | None = None


class SubtitleEntryUpdate(BaseModel):
    original_text: str | None = Field(default=None, max_length=2000)
    translated_text: str | None = Field(default=None, max_length=2000)
    start_time: int | None = Field(default=None, ge=0)
    end_time: int | None = Field(default=None, ge=0)
    start_timecode: str | None = Field(default=None, max_length=32)
    end_timecode: str | None = Field(default=None, max_length=32)
    review_status: ReviewStatus | None = None


class TimingShiftRequest(BaseModel):
    offset_ms: int = Field(..., ge=-3_600_000, le=3_600_000)
    entry_ids: list[uuid.UUID] | None = None
    from_sequence: int | None = Field(default=None, ge=1)
    to_sequence: int | None = Field(default=None, ge=1)


class TimingShiftResponse(BaseModel):
    updated_count: int
    offset_ms: int
    overlap_count: int


class SrtImportResponse(BaseModel):
    project: ProjectRead
    subtitle_count: int
    detected_language: str
    encoding_used: str
    overlap_count: int
    total_duration_ms: int
    warnings: list[str] = Field(default_factory=list)


class SubtitleReplaceRequest(BaseModel):
    find_text: str = Field(..., min_length=1, max_length=200)
    replace_text: str = Field(default="", max_length=200)
    field: str = Field(default="translated_text")  # "translated_text" | "original_text"
    case_sensitive: bool = False
    entry_ids: list[uuid.UUID] | None = None


class SubtitleReplaceResponse(BaseModel):
    updated_cues: int
    total_replacements: int
