from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.models import JobStatus, JobType, ProcessingJob, Project, SubtitleEntry
from app.schemas import ExportCheckItemRead, ExportCheckResponse
from app.services.subtitle import sanitize_filename, validate_and_render_export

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
    db: Session = Depends(get_db),
) -> ExportCheckResponse:
    project, entries = _load_project_and_entries(db, project_id)
    report = validate_and_render_export(
        entries,
        export_format=format,
        track=track,
        fallback_to_original=fallback_to_original,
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
    db: Session = Depends(get_db),
) -> Response:
    project, entries = _load_project_and_entries(db, project_id)
    report = validate_and_render_export(
        entries,
        export_format=format,
        track=track,
        fallback_to_original=fallback_to_original,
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
