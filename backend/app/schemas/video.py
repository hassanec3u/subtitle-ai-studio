from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.project import ProjectRead


class SubtitleTrackRead(BaseModel):
    stream_index: int
    subtitle_index: int
    codec_name: str
    language: str | None = None
    title: str | None = None
    is_text_based: bool
    is_default: bool


class ExtractTrackRequest(BaseModel):
    subtitle_index: int = Field(..., ge=0)


class VideoImportResponse(BaseModel):
    project: ProjectRead
    subtitle_count: int
    subtitle_source: str = "embedded"  # "embedded" | "manual_srt" | "none"
    detected_language: str
    overlap_count: int
    total_duration_ms: int
    file_size_bytes: int
    selected_track: SubtitleTrackRead | None = None
    available_tracks: list[SubtitleTrackRead] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
