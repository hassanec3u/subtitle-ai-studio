from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path

from app.core.config import get_settings

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str, fallback: str = "subtitles.srt") -> str:
    """Strip directory traversal components and unsafe characters from an uploaded name."""
    base = Path(filename or fallback).name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned or fallback


def save_project_upload(project_id: uuid.UUID, filename: str, data: bytes) -> Path:
    """Persist an uploaded source file under storage/uploads/<project_id>/."""
    settings = get_settings()
    safe_name = sanitize_filename(filename)
    target_dir = settings.storage_root / "uploads" / str(project_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name
    target_path.write_bytes(data)
    return target_path


def cleanup_project_storage(project_id: uuid.UUID) -> None:
    """Remove temporary upload/audio/export folders belonging to a deleted project."""
    settings = get_settings()
    for subdir in ("uploads", "audio", "exports"):
        target_dir = settings.storage_root / subdir / str(project_id)
        if target_dir.exists() and target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)


def resolve_project_video_path(project) -> Path | None:
    """Return the video file Path for a project (supporting zero-copy linked library files)."""
    settings = get_settings()
    ext_path = getattr(project, "external_media_path", None)
    if ext_path:
        lib_root = settings.media_library_root.resolve()
        candidate = Path(ext_path)
        if not candidate.is_absolute():
            candidate = (lib_root / candidate).resolve()
        else:
            candidate = candidate.resolve()
        if (candidate == lib_root or lib_root in candidate.parents) and candidate.exists():
            return candidate
    uploaded = settings.storage_root / "uploads" / str(project.id) / project.source_file
    if uploaded.exists():
        return uploaded
    return None


def resolve_project_playback_cache_dir(project_id: uuid.UUID) -> Path:
    """Return a writable cache directory inside storage/uploads/<project_id>/ for browser remux."""
    settings = get_settings()
    cache_dir = settings.storage_root / "uploads" / str(project_id)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir
