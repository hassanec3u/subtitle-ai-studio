from __future__ import annotations

import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.projects import to_project_read
from app.api.v1.translation import dispatch_translation_task
from app.core.config import get_settings
from app.models import (
    JobStatus,
    JobType,
    ProcessingJob,
    Project,
    ProjectSourceType,
    ProjectStatus,
    ReviewStatus,
    Series,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.providers import ProviderAuthError, ProviderError, ProviderRateLimitError
from app.schemas.series import (
    SeriesBatchUploadResponse,
    SeriesBibleGenerateRequest,
    SeriesCreate,
    SeriesDetailRead,
    SeriesRead,
    SeriesTranslateRequest,
    SeriesTranslateResponse,
    SeriesUpdate,
)
from app.schemas.translation import TranslationBibleResponse
from app.services.subtitle import (
    SrtParseError,
    cleanup_project_storage,
    parse_srt_bytes,
    sanitize_filename,
)
from app.services.translation import (
    TranslationSetupError,
    generate_series_translation_bible,
    resolve_configured_provider,
)
from app.services.video import (
    NoEmbeddedSubtitleError,
    VideoProcessingError,
    extract_embedded_subtitle_srt,
    probe_video_subtitles,
    select_best_subtitle_track,
)

router = APIRouter(prefix="/series", tags=["Series"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm"}

_EPISODE_PATTERNS = [
    re.compile(r"[Ss]\d{1,2}\s*[Ee](\d{1,3})"),
    re.compile(r"\b(?:ep|episode|épisode)\.?\s*(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}x(\d{1,3})\b", re.IGNORECASE),
]


def parse_episode_number(filename: str) -> int | None:
    """Extract episode number from common filenames like 'Snowfall - S01 E05 - Seven-Four.mp4'."""
    for pat in _EPISODE_PATTERNS:
        m = pat.search(filename)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                pass
    return None


def _build_series_read(db: Session, series: Series) -> SeriesRead:
    episodes = list(
        db.scalars(
            select(Project)
            .where(Project.series_id == series.id)
            .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
        ).all()
    )
    ep_ids = [e.id for e in episodes]
    total_cues = 0
    translated_cues = 0
    if ep_ids:
        total_cues = db.scalar(
            select(func.count(SubtitleEntry.id)).where(SubtitleEntry.project_id.in_(ep_ids))
        ) or 0
        translated_cues = db.scalar(
            select(func.count(SubtitleEntry.id)).where(
                SubtitleEntry.project_id.in_(ep_ids),
                SubtitleEntry.translated_text != "",
            )
        ) or 0
    completed_episodes = sum(1 for e in episodes if e.status == ProjectStatus.COMPLETED)

    return SeriesRead(
        id=series.id,
        name=series.name,
        description=series.description or "",
        source_language=series.source_language,
        target_language=series.target_language,
        translation_style=series.translation_style,
        translation_register=series.translation_register,
        translation_bible=series.translation_bible or "",
        library_folder=series.library_folder,
        episode_count=len(episodes),
        completed_episodes=completed_episodes,
        total_cues=total_cues,
        translated_cues=translated_cues,
        created_at=series.created_at,
        updated_at=series.updated_at,
    )


def build_series_detail(db: Session, series: Series) -> SeriesDetailRead:
    base = _build_series_read(db, series)
    episodes = list(
        db.scalars(
            select(Project)
            .where(Project.series_id == series.id)
            .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
        ).all()
    )
    return SeriesDetailRead(
        **base.model_dump(),
        episodes=[to_project_read(db, ep) for ep in episodes],
    )


@router.get("", response_model=list[SeriesRead])
def list_series(
    search: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
) -> list[SeriesRead]:
    stmt = select(Series)
    if search and search.strip():
        stmt = stmt.where(Series.name.ilike(f"%{search.strip()}%"))
    rows = db.scalars(stmt.order_by(Series.updated_at.desc())).all()
    return [_build_series_read(db, s) for s in rows]


@router.post("", response_model=SeriesDetailRead, status_code=status.HTTP_201_CREATED)
def create_series(
    payload: SeriesCreate,
    db: Session = Depends(get_db),
) -> SeriesDetailRead:
    series = Series(
        name=payload.name.strip(),
        description=payload.description.strip(),
        source_language=payload.source_language.strip().lower(),
        target_language=payload.target_language.strip().lower(),
        translation_style=payload.translation_style,
        translation_register=payload.translation_register,
        translation_bible=payload.translation_bible.strip(),
        library_folder=payload.library_folder,
    )
    db.add(series)
    db.commit()
    db.refresh(series)
    return build_series_detail(db, series)


@router.get("/{series_id}", response_model=SeriesDetailRead)
def get_series(
    series_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> SeriesDetailRead:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=404, detail="Série / dossier introuvable.")
    return build_series_detail(db, series)


@router.patch("/{series_id}", response_model=SeriesDetailRead)
def update_series(
    series_id: uuid.UUID,
    payload: SeriesUpdate,
    db: Session = Depends(get_db),
) -> SeriesDetailRead:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=404, detail="Série / dossier introuvable.")

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(series, key, value)
    series.updated_at = utcnow()
    db.commit()
    db.refresh(series)
    return build_series_detail(db, series)


@router.delete(
    "/{series_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_series(
    series_id: uuid.UUID,
    delete_episodes: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Response:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=404, detail="Série / dossier introuvable.")

    episodes = list(
        db.scalars(select(Project).where(Project.series_id == series_id)).all()
    )
    if delete_episodes:
        for ep in episodes:
            ep_id = ep.id
            db.delete(ep)
            cleanup_project_storage(ep_id)
    else:
        for ep in episodes:
            ep.series_id = None

    db.delete(series)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{series_id}/episodes/upload", response_model=SeriesBatchUploadResponse)
async def upload_series_episodes(
    series_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> SeriesBatchUploadResponse:
    """Multi-file drag & drop: upload multiple videos and/or matching .srt files into a Series."""
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=404, detail="Série / dossier introuvable.")

    settings = get_settings()
    max_video_bytes = settings.max_video_size_mb * 1024 * 1024
    max_srt_bytes = settings.max_srt_size_mb * 1024 * 1024

    video_uploads: list[UploadFile] = []
    srt_uploads_by_stem: dict[str, tuple[str, bytes]] = {}
    orphan_srts: list[tuple[str, bytes]] = []
    warnings: list[str] = []

    for up in files:
        fname = up.filename or "file"
        ext = Path(fname).suffix.lower()
        if ext == ".srt":
            raw = await up.read(max_srt_bytes + 1)
            if len(raw) <= max_srt_bytes:
                stem_key = Path(fname).stem.strip().lower()
                srt_uploads_by_stem[stem_key] = (fname, raw)
            else:
                warnings.append(f"{fname} ignoré (dépasse {settings.max_srt_size_mb} Mo).")
        elif ext in ALLOWED_VIDEO_EXTENSIONS:
            video_uploads.append(up)
        else:
            warnings.append(f"{fname} ignoré (format non supporté).")

    existing_count = db.scalar(
        select(func.count(Project.id)).where(Project.series_id == series.id)
    ) or 0
    next_ep_fallback = existing_count + 1
    imported_count = 0

    # Sort videos naturally by filename so episode numbers stay in order
    video_uploads.sort(key=lambda u: (u.filename or "").lower())
    used_srt_stems: set[str] = set()

    for up in video_uploads:
        orig_name = up.filename or "episode.mp4"
        safe_name = sanitize_filename(orig_name, fallback="episode.mp4")
        stem_key = Path(orig_name).stem.strip().lower()
        ep_num = parse_episode_number(orig_name) or next_ep_fallback
        next_ep_fallback = max(next_ep_fallback + 1, ep_num + 1)

        project_id = uuid.uuid4()
        upload_dir = settings.storage_root / "uploads" / str(project_id)
        upload_dir.mkdir(parents=True, exist_ok=True)
        video_path = upload_dir / safe_name

        total_written = 0
        try:
            with video_path.open("wb") as out:
                while True:
                    chunk = await up.read(1024 * 1024)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > max_video_bytes:
                        raise ValueError(f"{orig_name} dépasse {settings.max_video_size_mb} Mo.")
                    out.write(chunk)

            parsed = None
            if stem_key in srt_uploads_by_stem:
                used_srt_stems.add(stem_key)
                _, srt_bytes = srt_uploads_by_stem[stem_key]
                parsed = parse_srt_bytes(srt_bytes)
                (upload_dir / "manual.srt").write_bytes(srt_bytes)
            else:
                try:
                    tracks = probe_video_subtitles(video_path)
                    selected = select_best_subtitle_track(tracks, preferred_language=series.source_language)
                    srt_bytes = extract_embedded_subtitle_srt(video_path, subtitle_index=selected.subtitle_index)
                    parsed = parse_srt_bytes(srt_bytes)
                    (upload_dir / "extracted.srt").write_bytes(srt_bytes)
                except (NoEmbeddedSubtitleError, VideoProcessingError, SrtParseError):
                    warnings.append(f"{orig_name} : aucun SRT détecté (ajout manuel possible dans l'éditeur).")

            project = Project(
                id=project_id,
                series_id=series.id,
                episode_number=ep_num,
                name=Path(orig_name).stem[:255],
                source_file=safe_name,
                source_type=ProjectSourceType.VIDEO,
                source_language=series.source_language,
                target_language=series.target_language,
                ai_provider="openai",
                translation_style=series.translation_style,
                translation_register=series.translation_register,
                status=ProjectStatus.PENDING,
            )
            db.add(project)
            db.flush()

            if parsed is not None:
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
            db.commit()
            imported_count += 1
        except Exception as exc:
            db.rollback()
            cleanup_project_storage(project_id)
            warnings.append(f"{orig_name} : échec d'import ({exc}).")

    # Standalone SRT files that had no paired video in this drop
    for stem_key, (fname, srt_bytes) in sorted(srt_uploads_by_stem.items()):
        if stem_key in used_srt_stems:
            continue
        orphan_srts.append((fname, srt_bytes))

    for fname, srt_bytes in orphan_srts:
        try:
            parsed = parse_srt_bytes(srt_bytes)
            ep_num = parse_episode_number(fname) or next_ep_fallback
            next_ep_fallback = max(next_ep_fallback + 1, ep_num + 1)
            project = Project(
                series_id=series.id,
                episode_number=ep_num,
                name=Path(fname).stem[:255],
                source_file=sanitize_filename(fname, fallback="episode.srt"),
                source_type=ProjectSourceType.SRT,
                source_language=series.source_language,
                target_language=series.target_language,
                ai_provider="openai",
                translation_style=series.translation_style,
                translation_register=series.translation_register,
                status=ProjectStatus.PENDING,
            )
            db.add(project)
            db.flush()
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
            db.commit()
            imported_count += 1
        except SrtParseError as exc:
            db.rollback()
            warnings.append(f"{fname} : SRT invalide ({exc}).")

    series.updated_at = utcnow()
    db.commit()
    db.refresh(series)
    return SeriesBatchUploadResponse(
        series=build_series_detail(db, series),
        imported_count=imported_count,
        warnings=warnings,
    )


@router.post("/{series_id}/translate", response_model=SeriesTranslateResponse)
def translate_series_episodes(
    series_id: uuid.UUID,
    payload: SeriesTranslateRequest,
    db: Session = Depends(get_db),
) -> SeriesTranslateResponse:
    """Queue translation jobs for all episodes in a Series (or a chosen subset)."""
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=404, detail="Série / dossier introuvable.")

    try:
        resolve_configured_provider(db, "openai", require_active=True, model_override=payload.model)
    except TranslationSetupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    episodes = list(
        db.scalars(
            select(Project)
            .where(Project.series_id == series_id)
            .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
        ).all()
    )
    if payload.episode_ids:
        wanted = set(payload.episode_ids)
        episodes = [ep for ep in episodes if ep.id in wanted]

    queued_ids: list[uuid.UUID] = []
    skipped = 0
    messages: list[str] = []

    for ep in episodes:
        total_cues = db.scalar(
            select(func.count(SubtitleEntry.id)).where(SubtitleEntry.project_id == ep.id)
        ) or 0
        if total_cues == 0:
            skipped += 1
            messages.append(f"{ep.name} : ignoré (0 sous-titre).")
            continue

        if payload.mode == "resume":
            remaining = db.scalar(
                select(func.count(SubtitleEntry.id)).where(
                    SubtitleEntry.project_id == ep.id,
                    SubtitleEntry.translated_text == "",
                )
            ) or 0
            if remaining == 0:
                skipped += 1
                continue

        active_job = db.scalar(
            select(ProcessingJob).where(
                ProcessingJob.project_id == ep.id,
                ProcessingJob.job_type == JobType.TRANSLATION,
                ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
        )
        if active_job is not None:
            skipped += 1
            messages.append(f"{ep.name} : traduction déjà en cours.")
            continue

        job = ProcessingJob(
            project_id=ep.id,
            job_type=JobType.TRANSLATION,
            status=JobStatus.QUEUED,
            progress=0,
            error_message=None,
        )
        ep.status = ProjectStatus.PROCESSING
        ep.updated_at = utcnow()
        db.add(job)
        db.commit()
        db.refresh(job)

        try:
            dispatch_translation_task(
                project_id=ep.id,
                job_id=job.id,
                mode=payload.mode,
                provider_override="openai",
                model_override=payload.model,
                use_two_pass=payload.use_two_pass,
                entry_ids=None,
            )
            queued_ids.append(job.id)
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.error_message = f"Celery indisponible : {exc}"
            ep.status = ProjectStatus.ERROR
            db.commit()
            raise HTTPException(status_code=503, detail="La file Celery/Redis est indisponible.") from exc

    return SeriesTranslateResponse(
        series_id=series.id,
        queued_count=len(queued_ids),
        skipped_count=skipped,
        job_ids=queued_ids,
        messages=messages,
    )


@router.post("/{series_id}/bible/generate", response_model=TranslationBibleResponse)
def generate_series_bible(
    series_id: uuid.UUID,
    payload: SeriesBibleGenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> TranslationBibleResponse:
    """Pass 1 shared across the entire Series: build characters, tu/vous rules, and slang glossary."""
    try:
        bible = generate_series_translation_bible(
            db=db,
            series_id=series_id,
            model_override=payload.model if payload else None,
            episode_id=payload.episode_id if payload else None,
        )
    except TranslationSetupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ProviderAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ProviderRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return TranslationBibleResponse(translation_bible=bible)
