from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExportCheckItemRead(BaseModel):
    key: str
    label: str
    passed: bool
    severity: Literal["ok", "warning", "error"]
    detail: str


class ExportCheckResponse(BaseModel):
    valid: bool
    can_export: bool
    format: Literal["srt", "vtt"]
    track: Literal["translated", "original", "bilingual"]
    filename: str
    total_cues: int
    exported_cues: int
    empty_cues: int
    untranslated_cues: int
    overlap_count: int
    out_of_order_count: int
    invalid_timing_count: int
    encoding: str
    checks: list[ExportCheckItemRead] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    preview: str = ""


class VideoSoftSubExportRequest(BaseModel):
    container: Literal["mkv", "mp4"] = "mkv"
    track: Literal["translated", "original", "bilingual"] = "translated"
    include_original_track: bool = True
    fallback_to_original: bool = True
    strip_sdh: bool = False


class VideoSoftSubExportResponse(BaseModel):
    filename: str
    container: Literal["mkv", "mp4"]
    file_size_bytes: int
    subtitle_tracks_added: int
    download_url: str


class SaveSiblingSrtRequest(BaseModel):
    format: Literal["srt", "vtt"] = "srt"
    track: Literal["translated", "original", "bilingual"] = "translated"
    fallback_to_original: bool = True
    strip_sdh: bool = False


class SaveSiblingSrtResponse(BaseModel):
    filename: str
    relative_path: str
    host_display_path: str
    exported_cues: int
