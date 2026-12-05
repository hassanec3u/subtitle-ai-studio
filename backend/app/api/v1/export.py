from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.models import (
    JobStatus,
    JobType,
    ProcessingJob,
    Project,
    ProjectSourceType,
    SubtitleEntry,
)
from app.schemas import (
    ExportCheckItemRead,
    ExportCheckResponse,
    SaveSiblingSrtRequest,
    SaveSiblingSrtResponse,
    VideoSoftSubExportRequest,
    VideoSoftSubExportResponse,
)
from app.services.subtitle import (
    resolve_project_video_path,
    sanitize_filename,
    validate_and_render_export,
)
from app.services.video import VideoProcessingError, mux_soft_subtitles

router = APIRouter(prefix="/projects/{project_id}/export", tags=["Export"])


def _build_export_filename(
    project: Project,
    export_format: Literal["srt", "vtt"],
    track: Literal["translated", "original", "bilingual"],
) -> str:
    stem = Path(sanitize_filename(project.name or project.source_file, fallback="subtitles")).stem
    suffix = (
        project.target_language.lower()
        if track == "translated"
        else project.source_language.lower()
        if track == "original"
        else f"{project.source_language.lower()}_{project.target_language.lower()}"
    )
    return sanitize_filename(f"{stem}_{suffix}.{export_format}", fallback=f"subtitles.{export_format}")


def _load_project_and_entries(
    db: Session, project_id: uuid.UUID
) -> tuple[Project, list[SubtitleEntry]]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )
    entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    return project, entries


@router.get("/check", response_model=ExportCheckResponse)
def check_project_export(
    project_id: uuid.UUID,
    format: Literal["srt", "vtt"] = Query(default="srt"),
    track: Literal["translated", "original", "bilingual"] = Query(default="translated"),
    fallback_to_original: bool = Query(default=True),
    strip_sdh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> ExportCheckResponse:
    project, entries = _load_project_and_entries(db, project_id)
    report = validate_and_render_export(
        entries,
        export_format=format,
        track=track,
        fallback_to_original=fallback_to_original,
        strip_sdh=strip_sdh,
    )
    filename = _build_export_filename(project, format, track)

    return ExportCheckResponse(
        valid=report.valid,
        can_export=report.can_export,
        format=report.format,
        track=report.track,
        filename=filename,
        total_cues=report.total_cues,
        exported_cues=report.exported_cues,
        empty_cues=report.empty_cues,
        untranslated_cues=report.untranslated_cues,
        overlap_count=report.overlap_count,
        out_of_order_count=report.out_of_order_count,
        invalid_timing_count=report.invalid_timing_count,
        encoding=report.encoding,
        checks=[
            ExportCheckItemRead(
                key=item.key,
                label=item.label,
                passed=item.passed,
                severity=item.severity,
                detail=item.detail,
            )
            for item in report.checks
        ],
        warnings=report.warnings,
        errors=report.errors,
        preview=report.preview,
    )


@router.get("")
def download_project_export(
    project_id: uuid.UUID,
    format: Literal["srt", "vtt"] = Query(default="srt"),
    track: Literal["translated", "original", "bilingual"] = Query(default="translated"),
    fallback_to_original: bool = Query(default=True),
    strip_sdh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Response:
    project, entries = _load_project_and_entries(db, project_id)
    report = validate_and_render_export(
        entries,
        export_format=format,
        track=track,
        fallback_to_original=fallback_to_original,
        strip_sdh=strip_sdh,
    )
    if not report.can_export:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=" ".join(report.errors) or "Export impossible : vérifiez les sous-titres.",
        )

    filename = _build_export_filename(project, format, track)
    encoded = report.content.encode("utf-8")

    # Persist export artifact and log job in history
    settings = get_settings()
    export_dir = settings.storage_root / "exports" / str(project.id)
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / filename).write_bytes(encoded)

    job = ProcessingJob(
        project_id=project.id,
        job_type=JobType.EXPORT,
        status=JobStatus.COMPLETED,
        progress=100,
    )
    db.add(job)
    db.commit()

    media_type = "text/vtt; charset=utf-8" if format == "vtt" else "application/x-subrip; charset=utf-8"
    return Response(
        content=encoded,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Cues": str(report.exported_cues),
            "X-Export-Encoding": "UTF-8",
        },
    )


@router.post("/video", response_model=VideoSoftSubExportResponse)
def export_video_with_soft_subtitles(
    project_id: uuid.UUID,
    payload: VideoSoftSubExportRequest,
    db: Session = Depends(get_db),
) -> VideoSoftSubExportResponse:
    """Losslessly embed SRT subtitle track(s) directly inside the project's video (MKV or MP4)."""
    project, entries = _load_project_and_entries(db, project_id)
    if project.source_type != ProjectSourceType.VIDEO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce projet ne contient pas de fichier vidéo serveur (projet SRT uniquement).",
        )

    settings = get_settings()
    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Le fichier vidéo source est introuvable sur le serveur.",
        )

    primary_report = validate_and_render_export(
        entries,
        export_format="srt",
        track=payload.track,
        fallback_to_original=payload.fallback_to_original,
        strip_sdh=payload.strip_sdh,
    )
    if not primary_report.can_export:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=" ".join(primary_report.errors) or "Export impossible : vérifiez les sous-titres.",
        )

    export_dir = settings.storage_root / "exports" / str(project.id)
    export_dir.mkdir(parents=True, exist_ok=True)

    primary_srt_path = export_dir / "_softsub_primary.srt"
    primary_srt_path.write_bytes(primary_report.content.encode("utf-8"))

    secondary_srt_path: Path | None = None
    tracks_added = 1
    if payload.include_original_track and payload.track != "original":
        orig_report = validate_and_render_export(
            entries,
            export_format="srt",
            track="original",
            fallback_to_original=True,
            strip_sdh=payload.strip_sdh,
        )
        if orig_report.can_export:
            secondary_srt_path = export_dir / "_softsub_secondary.srt"
            secondary_srt_path.write_bytes(orig_report.content.encode("utf-8"))
            tracks_added = 2

    stem = Path(sanitize_filename(project.name or project.source_file, fallback="video")).stem
    suffix = (
        project.target_language.lower()
        if payload.track == "translated"
        else project.source_language.lower()
        if payload.track == "original"
        else f"{project.source_language.lower()}_{project.target_language.lower()}"
    )
    out_filename = sanitize_filename(
        f"{stem}_{suffix}_sub.{payload.container}",
        fallback=f"video_sub.{payload.container}",
    )
    output_path = export_dir / out_filename

    primary_lang = (
        project.source_language if payload.track == "original" else project.target_language
    )
    primary_title = (
        "Français"
        if payload.track == "translated" and project.target_language.lower() == "fr"
        else "Bilingue (VO + FR)"
        if payload.track == "bilingual"
        else f"Original ({project.source_language.upper()})"
        if payload.track == "original"
        else project.target_language.upper()
    )

    try:
        mux_soft_subtitles(
            video_path=video_path,
            primary_srt_path=primary_srt_path,
            output_path=output_path,
            container=payload.container,
            primary_language=primary_lang,
            primary_title=primary_title,
            secondary_srt_path=secondary_srt_path,
            secondary_language=project.source_language,
            secondary_title=f"Original ({project.source_language.upper()})",
        )
    except VideoProcessingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    finally:
        primary_srt_path.unlink(missing_ok=True)
        if secondary_srt_path is not None:
            secondary_srt_path.unlink(missing_ok=True)

    job = ProcessingJob(
        project_id=project.id,
        job_type=JobType.EXPORT,
        status=JobStatus.COMPLETED,
        progress=100,
    )
    db.add(job)
    db.commit()

    return VideoSoftSubExportResponse(
        filename=out_filename,
        container=payload.container,
        file_size_bytes=output_path.stat().st_size,
        subtitle_tracks_added=tracks_added,
        download_url=f"/api/v1/projects/{project.id}/export/video/download/{out_filename}",
    )


@router.get("/video/download/{filename}")
def download_exported_video(
    project_id: uuid.UUID,
    filename: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    """Stream a prepared soft-sub video file safely from disk."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")

    safe_name = sanitize_filename(filename, fallback="")
    if not safe_name or safe_name != filename or Path(safe_name).suffix.lower() not in (".mkv", ".mp4"):
        raise HTTPException(status_code=400, detail="Nom de fichier d'export invalide.")

    settings = get_settings()
    export_dir = (settings.storage_root / "exports" / str(project.id)).resolve()
    target = (export_dir / safe_name).resolve()
    if export_dir not in target.parents or not target.exists():
        raise HTTPException(status_code=404, detail="Fichier vidéo exporté introuvable.")

    media_type = "video/x-matroska" if target.suffix.lower() == ".mkv" else "video/mp4"
    return FileResponse(
        path=target,
        media_type=media_type,
        filename=safe_name,
    )


@router.post("/save-sibling-srt", response_model=SaveSiblingSrtResponse)
def save_sibling_subtitle_next_to_library_video(
    project_id: uuid.UUID,
    payload: SaveSiblingSrtRequest,
    db: Session = Depends(get_db),
) -> SaveSiblingSrtResponse:
    """Write `<video_stem>.fr.srt` right next to a linked local Videos library file for native VLC/MPV/TV playback."""
    project, entries = _load_project_and_entries(db, project_id)
    if not project.external_media_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cette option est réservée aux vidéos liées depuis la Bibliothèque Vidéos.",
        )

    settings = get_settings()
    root = settings.media_library_root.resolve()
    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists() or root not in video_path.parents:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fichier vidéo local introuvable dans la Bibliothèque Vidéos.",
        )

    report = validate_and_render_export(
        entries,
        export_format=payload.format,
        track=payload.track,
        fallback_to_original=payload.fallback_to_original,
        strip_sdh=payload.strip_sdh,
    )
    if not report.can_export:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=" ".join(report.errors) or "Export impossible : vérifiez les sous-titres.",
        )

    lang_tag = (
        project.target_language.lower()
        if payload.track == "translated"
        else project.source_language.lower()
        if payload.track == "original"
        else f"{project.source_language.lower()}-{project.target_language.lower()}"
    )
    sdh_suffix = ".nosdh" if payload.strip_sdh else ""
    out_name = f"{video_path.stem}.{lang_tag}{sdh_suffix}.{payload.format}"
    target_path = (video_path.parent / out_name).resolve()
    if root not in target_path.parents:
        raise HTTPException(status_code=400, detail="Chemin de destination non autorisé.")

    target_path.write_bytes(report.content.encode("utf-8"))
    rel_posix = target_path.relative_to(root).as_posix()
    host_root = (settings.media_library_host_path or str(root)).rstrip("/\\")
    host_display = f"{host_root}/{rel_posix}"

    db.add(
        ProcessingJob(
            project_id=project.id,
            job_type=JobType.EXPORT,
            status=JobStatus.COMPLETED,
            progress=100,
        )
    )
    db.commit()

    return SaveSiblingSrtResponse(
        filename=target_path.name,
        relative_path=rel_posix,
        host_display_path=host_display,
        exported_cues=report.exported_cues,
    )
