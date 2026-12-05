from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.models.enums import TranslationRegister, TranslationStyle
from app.schemas.project import ProjectRead
from app.schemas.series import SeriesDetailRead


class LibraryEntryRead(BaseModel):
    name: str
    relative_path: str
    is_dir: bool
    size_bytes: int = 0
    video_count: int = 0
    srt_count: int = 0
    has_sibling_srt: bool = False
    sibling_srt_name: str | None = None
    already_imported_project_id: uuid.UUID | None = None
    already_imported_series_id: uuid.UUID | None = None


class LibraryBrowseResponse(BaseModel):
    available: bool
    host_display_path: str
    current_path: str
    parent_path: str | None
    entries: list[LibraryEntryRead] = Field(default_factory=list)


class LibraryCreateFolderRequest(BaseModel):
    parent_path: str = ""
    folder_name: str = Field(..., min_length=1, max_length=180)


class LibraryImportFolderRequest(BaseModel):
    folder_path: str
    series_name: str | None = Field(default=None, max_length=255)
    series_id: uuid.UUID | None = None
    source_language: str = Field(default="en", min_length=2, max_length=16)
    target_language: str = Field(default="fr", min_length=2, max_length=16)
    translation_style: TranslationStyle = TranslationStyle.NATURAL
    translation_register: TranslationRegister = TranslationRegister.NEUTRAL


class LibraryImportFolderResponse(BaseModel):
    series: SeriesDetailRead
    imported_count: int
    skipped_count: int
    warnings: list[str] = Field(default_factory=list)


class LibraryImportFilesRequest(BaseModel):
    file_paths: list[str] = Field(..., min_length=1)
    series_id: uuid.UUID | None = None
    create_series_name: str | None = Field(default=None, max_length=255)
    source_language: str = Field(default="en", min_length=2, max_length=16)
    target_language: str = Field(default="fr", min_length=2, max_length=16)
    translation_style: TranslationStyle = TranslationStyle.NATURAL
    translation_register: TranslationRegister = TranslationRegister.NEUTRAL


class LibraryImportFilesResponse(BaseModel):
    series: SeriesDetailRead | None = None
    projects: list[ProjectRead] = Field(default_factory=list)
    imported_count: int
    warnings: list[str] = Field(default_factory=list)
