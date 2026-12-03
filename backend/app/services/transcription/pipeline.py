from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    JobStatus,
    ProcessingJob,
    Project,
    ProjectStatus,
    ReviewStatus,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.services.subtitle import ms_to_srt_timecode
from app.services.transcription.whisper_service import (
    TranscribedCue,
    WhisperTranscriptionClient,
    resolve_whisper_config,
)
from app.services.video import (
    VideoProcessingError,
    cleanup_project_audio,
    extract_audio_segments,
    probe_video,
)

logger = logging.getLogger(__name__)


def _render_srt_snapshot(cues: list[TranscribedCue]) -> str:
    blocks: list[str] = []
    for seq, cue in enumerate(cues, start=1):
        blocks.append(
            f"{seq}\n"
            f"{ms_to_srt_timecode(cue.start_time)} --> {ms_to_srt_timecode(cue.end_time)}\n"
            f"{cue.text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def run_video_transcription_pipeline(
    db: Session,
    project_id: uuid.UUID,
    audio_job_id: uuid.UUID,
    transcription_job_id: uuid.UUID,
    video_path: Path,
    *,
    requested_language: str = "auto",
    whisper_client: WhisperTranscriptionClient | None = None,
    segment_seconds: int = 900,
) -> tuple[ProcessingJob, ProcessingJob]:
    """Run FFmpeg audio extraction followed by Whisper transcription and SRT cue persistence."""
    settings = get_settings()
    project = db.get(Project, project_id)
    audio_job = db.get(ProcessingJob, audio_job_id)
    trans_job = db.get(ProcessingJob, transcription_job_id)

    if project is None or audio_job is None or trans_job is None:
        raise VideoProcessingError("Projet ou tâches vidéo introuvables.")

    audio_dir = settings.storage_root / "audio" / str(project_id)

    try:
        # ------------------------------------------------------------------
        # STEP 1: Probe video + FFmpeg audio extraction
        # ------------------------------------------------------------------
        audio_job.status = JobStatus.RUNNING
        audio_job.progress = 10
        audio_job.error_message = None
        project.status = ProjectStatus.PROCESSING
        project.updated_at = utcnow()
        db.commit()

        probe = probe_video(video_path)
        if not probe.has_audio:
            raise VideoProcessingError(
                "Cette vidéo ne contient aucune piste audio détectable."
            )
        if probe.duration_seconds > settings.max_video_duration_seconds:
            max_hours = round(settings.max_video_duration_seconds / 3600, 1)
            raise VideoProcessingError(
                f"Durée vidéo trop longue ({int(probe.duration_seconds)} s). "
                f"Limite maximale autorisée : {max_hours} h."
            )

        audio_job.progress = 35
        db.commit()

        segments = extract_audio_segments(
            video_path,
            audio_dir,
            duration_seconds=probe.duration_seconds,
            segment_seconds=segment_seconds,
        )

        audio_job.status = JobStatus.COMPLETED
        audio_job.progress = 100
        db.commit()

        # ------------------------------------------------------------------
        # STEP 2: Whisper transcription across all segments
        # ------------------------------------------------------------------
        trans_job.status = JobStatus.RUNNING
        trans_job.progress = 5
        trans_job.error_message = None
        db.commit()

        client = whisper_client or WhisperTranscriptionClient(resolve_whisper_config(db))
        lang_hint = (
            None
            if requested_language.strip().lower() in ("", "auto")
            else requested_language.strip().lower()
        )

        all_cues: list[TranscribedCue] = []
        detected_language: str | None = None
        total_segments = len(segments)

        for idx, seg in enumerate(segments, start=1):
            seg_result = client.transcribe_file(
                seg.path,
                offset_ms=seg.offset_ms,
                language=lang_hint,
            )
            all_cues.extend(seg_result.cues)
            if detected_language is None and seg_result.detected_language:
                detected_language = seg_result.detected_language

            trans_job.progress = min(92, max(10, int((idx / total_segments) * 90)))
            db.commit()

        if not all_cues:
            raise VideoProcessingError(
                "La transcription Whisper n'a détecté aucun dialogue dans la piste audio."
            )

        all_cues.sort(key=lambda c: (c.start_time, c.end_time))

        # Replace existing subtitle entries cleanly (supports safe retry)
        db.execute(delete(SubtitleEntry).where(SubtitleEntry.project_id == project_id))
        entries = [
            SubtitleEntry(
                project_id=project_id,
                sequence_number=seq,
                start_time=cue.start_time,
                end_time=cue.end_time,
                original_text=cue.text,
                translated_text="",
                review_status=ReviewStatus.UNTRANSLATED,
            )
            for seq, cue in enumerate(all_cues, start=1)
        ]
        db.add_all(entries)

        # Save generated SRT snapshot alongside the uploaded video
        srt_snapshot_path = video_path.parent / "transcribed.srt"
        srt_snapshot_path.write_text(_render_srt_snapshot(all_cues), encoding="utf-8")

        if detected_language and requested_language.strip().lower() in ("", "auto"):
            project.source_language = detected_language

        trans_job.status = JobStatus.COMPLETED
        trans_job.progress = 100
        trans_job.error_message = None
        project.status = ProjectStatus.PENDING
        project.updated_at = utcnow()
        db.commit()
        db.refresh(audio_job)
        db.refresh(trans_job)
        return audio_job, trans_job

    except Exception as exc:
        logger.exception("Video transcription pipeline failed for project %s", project_id)
        db.rollback()

        failed_audio = db.get(ProcessingJob, audio_job_id)
        failed_trans = db.get(ProcessingJob, transcription_job_id)
        failed_project = db.get(Project, project_id)

        if failed_audio and failed_audio.status != JobStatus.COMPLETED:
            failed_audio.status = JobStatus.FAILED
            failed_audio.error_message = str(exc)[:1000]
            if failed_trans and failed_trans.status == JobStatus.QUEUED:
                failed_trans.status = JobStatus.CANCELLED
                failed_trans.error_message = "Annulé suite à l'échec de l'extraction audio."
        elif failed_trans:
            failed_trans.status = JobStatus.FAILED
            failed_trans.error_message = str(exc)[:1000]

        if failed_project:
            failed_project.status = ProjectStatus.ERROR
            failed_project.updated_at = utcnow()

        db.commit()
        if failed_audio:
            db.refresh(failed_audio)
        if failed_trans:
            db.refresh(failed_trans)
        assert failed_audio is not None and failed_trans is not None
        return failed_audio, failed_trans

    finally:
        cleanup_project_audio(project_id)
