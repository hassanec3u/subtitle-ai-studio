from __future__ import annotations

import mimetypes
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.projects import to_project_read
from app.core.config import get_settings
from app.models import (
    JobStatus,
    JobType,
    ProcessingJob,
    Project,
    ProjectSourceType,
    ProjectStatus,
    ReviewStatus,
    SubtitleEntry,
    TranslationRegister,
    TranslationStyle,
)
from app.models.project import utcnow
from app.providers.catalog import PROVIDER_CATALOG
from app.schemas import ExtractTrackRequest, SubtitleTrackRead, VideoImportResponse
from app.services.subtitle import (
    SrtParseError,
    cleanup_project_storage,
    parse_srt_bytes,
    resolve_project_playback_cache_dir,
    resolve_project_video_path,
    sanitize_filename,
)
from app.services.video import (
    NoEmbeddedSubtitleError,
    SubtitleTrackInfo,
    VideoProcessingError,
    build_live_stream_command,
    ensure_browser_playable_media,
    extract_embedded_subtitle_srt,
    probe_media_info,
    probe_video_subtitles,
    schedule_playback_prewarm,
    select_best_subtitle_track,
)
from app.workers.tasks import dispatch_extraction_task

router = APIRouter(tags=["Video Embedded Subtitles"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm"}
VIDEO_MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}
STREAM_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def _to_track_read(track: SubtitleTrackInfo) -> SubtitleTrackRead:
    return SubtitleTrackRead(
        stream_index=track.stream_index,
        subtitle_index=track.subtitle_index,
        codec_name=track.codec_name,
        language=track.language,
        title=track.title,
        is_text_based=track.is_text_based,
        is_default=track.is_default,
    )


@router.post(
    "/projects/import-video",
    response_model=VideoImportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_video_with_embedded_subtitles(
    file: UploadFile = File(...),
    srt_file: UploadFile | None = File(default=None),
    name: str | None = Form(default=None),
    source_language: str = Form(default="auto"),
    target_language: str = Form(default="fr"),
    ai_provider: str = Form(default="openai"),
    translation_style: TranslationStyle = Form(default=TranslationStyle.NATURAL),
    translation_register: TranslationRegister = Form(default=TranslationRegister.NEUTRAL),
    subtitle_index: int | None = Form(default=None),
    db: Session = Depends(get_db),
) -> VideoImportResponse:
    """Import a video, extract an embedded text subtitle track if present, or accept a manual SRT.

    If no embedded text subtitle track exists and no manual SRT was attached, the video
    project is still kept open with 0 subtitles so the user can attach a .srt manually
    inside the studio editor without re-uploading the video.
    """
    settings = get_settings()

    if ai_provider not in PROVIDER_CATALOG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Fournisseur IA inconnu : '{ai_provider}'.",
        )

    original_filename = file.filename or "video.mkv"
    ext = Path(original_filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format vidéo non supporté. Formats acceptés : MP4, MKV, MOV, WebM.",
        )

    # Validate optional manual SRT upfront before streaming a large video
    manual_srt_bytes: bytes | None = None
    if srt_file is not None and srt_file.filename:
        if not srt_file.filename.lower().endswith(".srt"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier de sous-titres associé doit être au format .srt.",
            )
        max_srt_bytes = settings.max_srt_size_mb * 1024 * 1024
        manual_srt_bytes = await srt_file.read(max_srt_bytes + 1)
        if len(manual_srt_bytes) > max_srt_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Le fichier SRT dépasse la limite de {settings.max_srt_size_mb} Mo.",
            )

    safe_filename = sanitize_filename(original_filename, fallback=f"video{ext}")
    resolved_name = (name or "").strip() or Path(safe_filename).stem
    requested_lang = source_language.strip().lower() or "auto"

    project_id = uuid.uuid4()
    target_dir = settings.storage_root / "uploads" / str(project_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    video_path = target_dir / safe_filename

    max_bytes = settings.max_video_size_mb * 1024 * 1024
    total_written = 0

    try:
        with video_path.open("wb") as out:
            while True:
                chunk = await file.read(STREAM_CHUNK_SIZE)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"La vidéo dépasse la limite maximale autorisée ({settings.max_video_size_mb} Mo).",
                    )
                out.write(chunk)

        if total_written == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier vidéo importé est vide.",
            )

        tracks: list[SubtitleTrackInfo] = []
        try:
            tracks = probe_video_subtitles(video_path)
        except VideoProcessingError:
            tracks = []

        selected: SubtitleTrackInfo | None = None
        parsed = None
        subtitle_source = "none"
        warnings: list[str] = []

        if manual_srt_bytes is not None:
            try:
                parsed = parse_srt_bytes(manual_srt_bytes)
            except SrtParseError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(exc),
                ) from exc
            (target_dir / "manual.srt").write_bytes(manual_srt_bytes)
            subtitle_source = "manual_srt"
            warnings = list(parsed.warnings)
        else:
            try:
                selected = select_best_subtitle_track(
                    tracks,
                    preferred_language=None if requested_lang == "auto" else requested_lang,
                    explicit_subtitle_index=subtitle_index,
                )
                srt_bytes = extract_embedded_subtitle_srt(
                    video_path,
                    subtitle_index=selected.subtitle_index,
                )
                parsed = parse_srt_bytes(srt_bytes)
                (target_dir / "extracted.srt").write_bytes(srt_bytes)
                subtitle_source = "embedded"
                warnings = list(parsed.warnings)
            except NoEmbeddedSubtitleError as exc:
                subtitle_source = "none"
                warnings.append(
                    f"{exc} Vous pouvez importer un fichier .srt manuellement dans l'éditeur."
                )
            except (VideoProcessingError, SrtParseError) as exc:
                subtitle_source = "none"
                warnings.append(
                    f"Extraction automatique impossible ({exc}). Importez un fichier .srt manuellement."
                )

        if parsed is not None:
            resolved_source_lang = (
                (selected.language if selected else None) or parsed.detected_language
                if requested_lang == "auto"
                else requested_lang
            )
        else:
            resolved_source_lang = "en" if requested_lang == "auto" else requested_lang

        project = Project(
            id=project_id,
            name=resolved_name[:255],
            source_file=safe_filename,
            source_type=ProjectSourceType.VIDEO,
            source_language=resolved_source_lang,
            target_language=target_language.strip().lower() or "fr",
            ai_provider=ai_provider,
            translation_style=translation_style,
            translation_register=translation_register,
            status=ProjectStatus.PENDING,
        )
        db.add(project)
        db.flush()

        if parsed is not None:
            entries = [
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
            db.add_all(entries)

            job = ProcessingJob(
                project_id=project.id,
                job_type=JobType.SRT_PARSE,
                status=JobStatus.COMPLETED,
                progress=100,
            )
            db.add(job)

        db.commit()
        db.refresh(project)

        # Prepare browser-playable MP4/AAC copy if audio is AC3/EAC3/DTS or container is MKV
        ensure_browser_playable_media(video_path)

    except HTTPException:
        db.rollback()
        cleanup_project_storage(project_id)
        raise
    except Exception:
        db.rollback()
        cleanup_project_storage(project_id)
        raise

    return VideoImportResponse(
        project=to_project_read(db, project),
        subtitle_count=len(parsed.cues) if parsed else 0,
        subtitle_source=subtitle_source,
        detected_language=resolved_source_lang,
        overlap_count=parsed.overlap_count if parsed else 0,
        total_duration_ms=parsed.total_duration_ms if parsed else 0,
        file_size_bytes=total_written,
        selected_track=_to_track_read(selected) if selected else None,
        available_tracks=[_to_track_read(t) for t in tracks],
        warnings=warnings,
    )


@router.get(
    "/projects/{project_id}/subtitle-tracks",
    response_model=list[SubtitleTrackRead],
)
def list_video_subtitle_tracks(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[SubtitleTrackRead]:
    """List all embedded subtitle tracks inside an uploaded video project."""
    settings = get_settings()
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    if project.source_type != ProjectSourceType.VIDEO:
        return []

    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists():
        return []

    try:
        tracks = probe_video_subtitles(video_path)
    except VideoProcessingError:
        return []

    return [_to_track_read(t) for t in tracks]


@router.post(
    "/projects/{project_id}/extract-track",
    response_model=VideoImportResponse,
)
def switch_extracted_subtitle_track(
    project_id: uuid.UUID,
    payload: ExtractTrackRequest,
    db: Session = Depends(get_db),
) -> VideoImportResponse:
    """Re-extract a specific embedded text subtitle track from an uploaded video project."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    if project.source_type != ProjectSourceType.VIDEO:
        raise HTTPException(status_code=400, detail="Ce projet n'est pas un projet vidéo.")

    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists():
        raise HTTPException(status_code=404, detail="Fichier vidéo introuvable sur le serveur.")

    settings = get_settings()
    try:
        tracks = probe_video_subtitles(video_path)
        selected = select_best_subtitle_track(
            tracks,
            explicit_subtitle_index=payload.subtitle_index,
        )
    except (NoEmbeddedSubtitleError, VideoProcessingError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    file_size = video_path.stat().st_size
    if file_size > settings.async_extract_threshold_mb * 1024 * 1024:
        # Large file (>1.5 GB): extract asynchronously in Celery using mkvextract/FFmpeg
        job = ProcessingJob(
            project_id=project.id,
            job_type=JobType.SRT_PARSE,
            status=JobStatus.QUEUED,
            progress=5,
        )
        db.add(job)
        project.status = ProjectStatus.PROCESSING
        project.updated_at = utcnow()
        db.commit()
        db.refresh(project)
        try:
            dispatch_extraction_task(
                project_id=project.id,
                job_id=job.id,
                subtitle_index=selected.subtitle_index,
            )
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.error_message = "La file Celery/Redis est indisponible pour l'extraction."
            project.status = ProjectStatus.PENDING
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="La file Celery/Redis est indisponible pour l'extraction.",
            ) from exc

        return VideoImportResponse(
            project=to_project_read(db, project),
            subtitle_count=0,
            subtitle_source="embedded",
            detected_language=selected.language or project.source_language,
            overlap_count=0,
            total_duration_ms=0,
            file_size_bytes=file_size,
            selected_track=_to_track_read(selected),
            available_tracks=[_to_track_read(t) for t in tracks],
            warnings=[
                "Extraction rapide des sous-titres lancée en arrière-plan (fichier volumineux) — les répliques apparaîtront automatiquement dès que c'est terminé."
            ],
        )

    try:
        srt_bytes = extract_embedded_subtitle_srt(
            video_path,
            subtitle_index=selected.subtitle_index,
        )
        parsed = parse_srt_bytes(srt_bytes)
    except (NoEmbeddedSubtitleError, VideoProcessingError, SrtParseError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    cache_dir = resolve_project_playback_cache_dir(project.id)
    (cache_dir / "extracted.srt").write_bytes(srt_bytes)
    db.execute(delete(SubtitleEntry).where(SubtitleEntry.project_id == project.id))
    entries = [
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
    db.add_all(entries)
    if selected.language:
        project.source_language = selected.language
    project.status = ProjectStatus.PENDING
    project.updated_at = utcnow()
    db.commit()
    db.refresh(project)

    return VideoImportResponse(
        project=to_project_read(db, project),
        subtitle_count=len(parsed.cues),
        subtitle_source="embedded",
        detected_language=selected.language or parsed.detected_language,
        overlap_count=parsed.overlap_count,
        total_duration_ms=parsed.total_duration_ms,
        file_size_bytes=video_path.stat().st_size,
        selected_track=_to_track_read(selected),
        available_tracks=[_to_track_read(t) for t in tracks],
        warnings=parsed.warnings,
    )


def _prewarm_next_series_episode(db: Session, current_project: Project) -> None:
    """Silently pre-warm playback.mp4 for episode N+1 while the user watches episode N."""
    if current_project.series_id is None:
        return
    siblings = list(
        db.scalars(
            select(Project)
            .where(Project.series_id == current_project.series_id)
            .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
        ).all()
    )
    for idx, ep in enumerate(siblings):
        if ep.id == current_project.id and idx + 1 < len(siblings):
            next_ep = siblings[idx + 1]
            if next_ep.source_type == ProjectSourceType.VIDEO:
                next_video_path = resolve_project_video_path(next_ep)
                schedule_playback_prewarm(
                    next_video_path,
                    cache_dir=resolve_project_playback_cache_dir(next_ep.id),
                    delay_seconds=4.0,
                )
            break


@router.get("/projects/{project_id}/media/info")
def get_project_media_info(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return video/audio codec metadata, duration_ms, and streaming strategy (direct / cached / live_transcode)."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    if project.source_type != ProjectSourceType.VIDEO:
        raise HTTPException(status_code=400, detail="Ce projet n'a pas de fichier vidéo associé.")

    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists():
        raise HTTPException(status_code=404, detail="Fichier vidéo introuvable sur le serveur.")

    info = probe_media_info(video_path)
    return {
        "video_codec": info.video_codec,
        "video_pix_fmt": info.video_pix_fmt,
        "audio_codec": info.audio_codec,
        "duration_ms": info.duration_ms,
        "file_size_bytes": info.file_size_bytes,
        "is_10bit": info.is_10bit,
        "streaming_mode": info.streaming_mode,
    }


def _iter_ffmpeg_live_stream(cmd: list[str]) -> Iterator[bytes]:
    """Stream fragmented MP4 bytes directly from FFmpeg stdout and always terminate FFmpeg on disconnect."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=256 * 1024,
    )
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(64 * 1024)
            if not chunk:
                break
            yield chunk
    finally:
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


@router.get("/projects/{project_id}/media")
def stream_project_media(
    project_id: uuid.UUID,
    request: Request,
    start: float = Query(default=0.0, ge=0.0),
    db: Session = Depends(get_db),
) -> Response:
    """Serve project video via direct file, fast AAC cache (<=5GB), or zero-disk live fMP4 stream (>5GB / 10-bit HDR)."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    if project.source_type != ProjectSourceType.VIDEO:
        raise HTTPException(status_code=400, detail="Ce projet n'a pas de fichier vidéo associé.")

    video_path = resolve_project_video_path(project)
    if video_path is None or not video_path.exists():
        raise HTTPException(status_code=404, detail="Fichier vidéo introuvable sur le serveur.")

    info = probe_media_info(video_path)

    # Large files (>5 GB, e.g. 30 GB 4K UHD Blu-ray) or 10-bit HEVC: stream fragmented MP4 on-the-fly (0 bytes on disk)
    if info.streaming_mode == "live_transcode":
        cmd = build_live_stream_command(video_path, info, start_seconds=start)
        return StreamingResponse(
            _iter_ffmpeg_live_stream(cmd),
            media_type="video/mp4",
            headers={
                "Cache-Control": "no-store",
                "X-Streaming-Mode": "live_transcode",
            },
        )

    playable_path = ensure_browser_playable_media(
        video_path,
        cache_dir=resolve_project_playback_cache_dir(project.id),
    )

    # On initial playback open, silently pre-warm the next episode in the series (N+1)
    range_header = request.headers.get("range")
    if project.series_id is not None and (not range_header or range_header.startswith("bytes=0-")):
        try:
            _prewarm_next_series_episode(db, project)
        except Exception:
            pass

    ext = playable_path.suffix.lower()
    media_type = (
        VIDEO_MEDIA_TYPES.get(ext)
        or mimetypes.guess_type(str(playable_path))[0]
        or "application/octet-stream"
    )
    return FileResponse(path=playable_path, media_type=media_type, filename=playable_path.name)
