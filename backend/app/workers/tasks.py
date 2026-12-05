from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import (
    JobStatus,
    ProcessingJob,
    Project,
    ProjectStatus,
    ReviewStatus,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.services.subtitle import (
    parse_srt_bytes,
    resolve_project_playback_cache_dir,
    resolve_project_video_path,
)
from app.services.translation import run_project_translation_job
from app.services.video import (
    extract_embedded_subtitle_srt,
    probe_video_subtitles,
    select_best_subtitle_track,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="studio.translate_project")
def translate_project_task(
    project_id: str,
    job_id: str,
    mode: str = "resume",
    provider_override: str | None = None,
    model_override: str | None = None,
    use_two_pass: bool = True,
    entry_ids: list[str] | None = None,
) -> dict[str, object]:
    """Celery worker task executing 2-pass contextual batch translation in the background."""
    db = SessionLocal()
    try:
        parsed_entries = [uuid.UUID(eid) for eid in entry_ids] if entry_ids else None
        job = run_project_translation_job(
            db=db,
            project_id=uuid.UUID(project_id),
            job_id=uuid.UUID(job_id),
            mode=mode,
            provider_override=provider_override,
            model_override=model_override,
            use_two_pass=use_two_pass,
            entry_ids=parsed_entries,
        )
        return {
            "job_id": str(job.id),
            "status": job.status.value,
            "progress": job.progress,
            "error_message": job.error_message,
        }
    finally:
        db.close()


def run_project_extraction_job(
    db: Session,
    *,
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    subtitle_index: int | None = None,
) -> ProcessingJob:
    """Extract an embedded subtitle track from a large video (mkvextract/FFmpeg) and store cues in DB."""
    job = db.get(ProcessingJob, job_id)
    project = db.get(Project, project_id)
    if job is None or project is None:
        raise ValueError("Projet ou tâche d'extraction introuvable.")

    try:
        job.status = JobStatus.RUNNING
        job.progress = 15
        job.error_message = None
        project.status = ProjectStatus.PROCESSING
        project.updated_at = utcnow()
        db.commit()

        video_path = resolve_project_video_path(project)
        if video_path is None or not video_path.exists():
            raise ValueError("Fichier vidéo introuvable sur le serveur.")

        tracks = probe_video_subtitles(video_path)
        selected = select_best_subtitle_track(
            tracks,
            preferred_language=project.source_language,
            explicit_subtitle_index=subtitle_index,
        )
        job.progress = 30
        db.commit()

        srt_bytes = extract_embedded_subtitle_srt(
            video_path,
            subtitle_index=selected.subtitle_index,
            timeout_seconds=900,
        )
        job.progress = 85
        db.commit()

        parsed = parse_srt_bytes(srt_bytes)
        cache_dir = resolve_project_playback_cache_dir(project.id)
        (cache_dir / "extracted.srt").write_bytes(srt_bytes)

        db.execute(delete(SubtitleEntry).where(SubtitleEntry.project_id == project.id))
        db.add_all(
            [
                SubtitleEntry(
                    project_id=project.id,
                    sequence_number=cue.sequence_number,
                    start_time=cue.start_time,
                    end_time=cue.end_time,
                    original_text=cue.text,
                    translated_text="",
                    review_status=ReviewStatus.UNTRANSLATED,
                )
                for cue in parsed.cues
            ]
        )
        if selected.language:
            project.source_language = selected.language
        project.status = ProjectStatus.PENDING
        project.updated_at = utcnow()

        job.status = JobStatus.COMPLETED
        job.progress = 100
        job.error_message = None
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        logger.exception("Subtitle extraction job %s failed for project %s", job_id, project_id)
        db.rollback()
        failed_job = db.get(ProcessingJob, job_id)
        failed_project = db.get(Project, project_id)
        if failed_job is not None:
            failed_job.status = JobStatus.FAILED
            failed_job.error_message = str(exc)[:1000]
        if failed_project is not None:
            failed_project.status = ProjectStatus.PENDING
            failed_project.updated_at = utcnow()
        db.commit()
        if failed_job is not None:
            db.refresh(failed_job)
            return failed_job
        raise


@celery_app.task(name="studio.extract_subtitles")
def extract_embedded_subtitles_task(
    project_id: str,
    job_id: str,
    subtitle_index: int | None = None,
) -> dict[str, object]:
    """Celery worker task extracting embedded SRT tracks from large MKV/video files without HTTP timeouts."""
    db = SessionLocal()
    try:
        job = run_project_extraction_job(
            db=db,
            project_id=uuid.UUID(project_id),
            job_id=uuid.UUID(job_id),
            subtitle_index=subtitle_index,
        )
        return {
            "job_id": str(job.id),
            "status": job.status.value,
            "progress": job.progress,
            "error_message": job.error_message,
        }
    finally:
        db.close()


def dispatch_extraction_task(
    *,
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    subtitle_index: int | None = None,
) -> str:
    """Enqueue an embedded subtitle extraction task onto Celery/Redis."""
    async_res = extract_embedded_subtitles_task.delay(
        project_id=str(project_id),
        job_id=str(job_id),
        subtitle_index=subtitle_index,
    )
    return str(async_res.id)
