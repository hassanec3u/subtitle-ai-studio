from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.projects import to_project_read
from app.api.v1.series import ALLOWED_VIDEO_EXTENSIONS, build_series_detail, parse_episode_number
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
from app.schemas.library import (
    LibraryBrowseResponse,
    LibraryCreateFolderRequest,
    LibraryEntryRead,
    LibraryImportFilesRequest,
    LibraryImportFilesResponse,
    LibraryImportFolderRequest,
    LibraryImportFolderResponse,
)
from app.services.subtitle import SrtParseError, parse_srt_bytes, sanitize_filename
from app.services.video import (
    NoEmbeddedSubtitleError,
    VideoProcessingError,
    extract_embedded_subtitle_srt,
    probe_video_subtitles,
    select_best_subtitle_track,
)
from app.workers.tasks import dispatch_extraction_task

router = APIRouter(prefix="/library", tags=["Local Library"])


def _safe_resolve_library_path(relative_path: str) -> tuple[Path, Path]:
    """Confine any requested relative path strictly inside media_library_root."""
    settings = get_settings()
    root = settings.media_library_root.resolve()
    cleaned = (relative_path or "").strip().replace("\\", "/").lstrip("/")
    target = (root / cleaned).resolve() if cleaned else root
    if target != root and root not in target.parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chemin en dehors du dossier bibliothèque autorisé.",
        )
    return root, target


def _find_sibling_srt(video_file: Path) -> Path | None:
    direct = video_file.with_suffix(".srt")
    if direct.exists() and direct.is_file():
        return direct
    stem_lower = video_file.stem.lower()
    for sibling in video_file.parent.iterdir():
        if sibling.is_file() and sibling.suffix.lower() == ".srt":
            if sibling.stem.lower() == stem_lower or sibling.stem.lower().startswith(stem_lower + "."):
                return sibling
    return None


def _link_library_video_as_project(
    db: Session,
    *,
    root: Path,
    video_file: Path,
    series: Series | None,
    episode_number: int | None,
    source_language: str,
    target_language: str,
    translation_style,
    translation_register,
    warnings: list[str],
    pending_async_extractions: list[tuple[uuid.UUID, uuid.UUID, int]],
) -> Project:
    """Create a zero-copy Project linked directly to a video inside /media_library."""
    settings = get_settings()
    rel_posix = video_file.relative_to(root).as_posix()
    parsed = None
    sibling_srt = _find_sibling_srt(video_file)
    resolved_src_lang = source_language
    async_subtitle_index: int | None = None

    if sibling_srt is not None:
        try:
            parsed = parse_srt_bytes(sibling_srt.read_bytes())
        except SrtParseError as exc:
            warnings.append(f"{sibling_srt.name} illisible ({exc}).")
    else:
        try:
            tracks = probe_video_subtitles(video_file)
            selected = select_best_subtitle_track(tracks, preferred_language=source_language)
            if selected.language:
                resolved_src_lang = selected.language
            file_size = video_file.stat().st_size
            async_threshold = settings.async_extract_threshold_mb * 1024 * 1024
            if file_size > async_threshold:
                # Large MKV/video (e.g. 30 GB UHD): queue non-blocking Celery extraction via mkvextract/FFmpeg
                async_subtitle_index = selected.subtitle_index
                warnings.append(
                    f"{video_file.name} : extraction rapide des sous-titres lancée en arrière-plan (fichier volumineux)."
                )
            else:
                srt_bytes = extract_embedded_subtitle_srt(
                    video_file, subtitle_index=selected.subtitle_index
                )
                parsed = parse_srt_bytes(srt_bytes)
        except (NoEmbeddedSubtitleError, VideoProcessingError, SrtParseError):
            warnings.append(f"{video_file.name} : aucun SRT trouvé (import manuel possible).")

    project = Project(
        series_id=series.id if series else None,
        episode_number=episode_number,
        external_media_path=rel_posix,
        name=video_file.stem[:255],
        source_file=sanitize_filename(video_file.name, fallback="video.mp4"),
        source_type=ProjectSourceType.VIDEO,
        source_language=resolved_src_lang,
        target_language=target_language,
        ai_provider="openai",
        translation_style=translation_style,
        translation_register=translation_register,
        status=ProjectStatus.PROCESSING if async_subtitle_index is not None else ProjectStatus.PENDING,
    )
    db.add(project)
    db.flush()

    if async_subtitle_index is not None:
        job = ProcessingJob(
            project_id=project.id,
            job_type=JobType.SRT_PARSE,
            status=JobStatus.QUEUED,
            progress=5,
        )
        db.add(job)
        db.flush()
        pending_async_extractions.append((project.id, job.id, async_subtitle_index))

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

    return project


@router.get("/browse", response_model=LibraryBrowseResponse)
def browse_local_library(
    path: str = Query(default=""),
    db: Session = Depends(get_db),
) -> LibraryBrowseResponse:
    """Browse folders and video files inside the mounted local Videos library."""
    settings = get_settings()
    root, target = _safe_resolve_library_path(path)
    display_root = settings.media_library_host_path or str(root)

    if not root.exists() or not target.exists() or not target.is_dir():
        return LibraryBrowseResponse(
            available=False,
            host_display_path=display_root,
            current_path="",
            parent_path=None,
            entries=[],
        )

    existing_by_ext = {
        p.external_media_path: p.id
        for p in db.scalars(
            select(Project).where(Project.external_media_path.is_not(None))
        ).all()
        if p.external_media_path
    }
    series_by_folder = {
        s.library_folder: s.id
        for s in db.scalars(
            select(Series).where(Series.library_folder.is_not(None))
        ).all()
        if s.library_folder
    }

    entries: list[LibraryEntryRead] = []
    try:
        children = sorted(
            target.iterdir(),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
    except PermissionError:
        children = []

    for child in children:
        if child.name.startswith("."):
            continue
        rel = child.relative_to(root).as_posix()
        if child.is_dir():
            vid_count = 0
            srt_count = 0
            try:
                for sub in child.iterdir():
                    if sub.is_file():
                        ext = sub.suffix.lower()
                        if ext in ALLOWED_VIDEO_EXTENSIONS:
                            vid_count += 1
                        elif ext == ".srt":
                            srt_count += 1
            except PermissionError:
                pass
            entries.append(
                LibraryEntryRead(
                    name=child.name,
                    relative_path=rel,
                    is_dir=True,
                    video_count=vid_count,
                    srt_count=srt_count,
                    already_imported_series_id=series_by_folder.get(rel),
                )
            )
        elif child.is_file() and child.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS:
            sibling = _find_sibling_srt(child)
            entries.append(
                LibraryEntryRead(
                    name=child.name,
                    relative_path=rel,
                    is_dir=False,
                    size_bytes=child.stat().st_size,
                    has_sibling_srt=sibling is not None,
                    sibling_srt_name=sibling.name if sibling else None,
                    already_imported_project_id=existing_by_ext.get(rel),
                )
            )

    current_rel = "" if target == root else target.relative_to(root).as_posix()
    parent_rel: str | None = None
    if target != root:
        p = target.parent
        parent_rel = "" if p == root else p.relative_to(root).as_posix()

    return LibraryBrowseResponse(
        available=True,
        host_display_path=display_root,
        current_path=current_rel,
        parent_path=parent_rel,
        entries=entries,
    )


@router.post("/folders", status_code=status.HTTP_201_CREATED)
def create_library_folder(payload: LibraryCreateFolderRequest) -> dict[str, str]:
    """Create a new subfolder inside the mounted local Videos library."""
    root, parent = _safe_resolve_library_path(payload.parent_path)
    if not parent.exists() or not parent.is_dir():
        raise HTTPException(status_code=404, detail="Dossier parent introuvable dans la bibliothèque.")

    raw_name = payload.folder_name.strip()
    if not raw_name or any(ch in raw_name for ch in ("/", "\\", "..", ":", "*", "?", '"', "<", ">", "|")):
        raise HTTPException(status_code=400, detail="Nom de dossier invalide.")

    new_dir = (parent / raw_name).resolve()
    if root not in new_dir.parents:
        raise HTTPException(status_code=400, detail="Chemin de dossier non autorisé.")

    new_dir.mkdir(parents=True, exist_ok=True)
    return {"relative_path": new_dir.relative_to(root).as_posix(), "name": new_dir.name}


@router.post("/import-folder", response_model=LibraryImportFolderResponse)
def import_library_folder_as_series(
    payload: LibraryImportFolderRequest,
    db: Session = Depends(get_db),
) -> LibraryImportFolderResponse:
    """Zero-copy 1-click import of all video episodes in a local Videos folder into a Series."""
    root, folder = _safe_resolve_library_path(payload.folder_path)
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=404, detail="Dossier introuvable dans la bibliothèque.")

    video_files = sorted(
        [
            p
            for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS
        ],
        key=lambda p: (parse_episode_number(p.name) or 9999, p.name.lower()),
    )
    if not video_files:
        raise HTTPException(
            status_code=400,
            detail="Ce dossier ne contient aucun fichier vidéo (.mp4, .mkv, .mov, .webm).",
        )

    rel_folder = "" if folder == root else folder.relative_to(root).as_posix()

    if payload.series_id is not None:
        series = db.get(Series, payload.series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="Série cible introuvable.")
    else:
        series_name = (payload.series_name or "").strip() or folder.name
        series = Series(
            name=series_name[:255],
            source_language=payload.source_language.strip().lower(),
            target_language=payload.target_language.strip().lower(),
            translation_style=payload.translation_style,
            translation_register=payload.translation_register,
            library_folder=rel_folder or None,
        )
        db.add(series)
        db.flush()

    existing_paths = set(
        db.scalars(
            select(Project.external_media_path).where(
                Project.series_id == series.id,
                Project.external_media_path.is_not(None),
            )
        ).all()
    )
    existing_count = db.scalar(
        select(func.count(Project.id)).where(Project.series_id == series.id)
    ) or 0
    next_ep_fallback = existing_count + 1
    imported = 0
    skipped = 0
    warnings: list[str] = []
    pending_extractions: list[tuple[uuid.UUID, uuid.UUID, int]] = []

    for vf in video_files:
        rel_posix = vf.relative_to(root).as_posix()
        if rel_posix in existing_paths:
            skipped += 1
            continue
        ep_num = parse_episode_number(vf.name) or next_ep_fallback
        next_ep_fallback = max(next_ep_fallback + 1, ep_num + 1)

        _link_library_video_as_project(
            db,
            root=root,
            video_file=vf,
            series=series,
            episode_number=ep_num,
            source_language=series.source_language,
            target_language=series.target_language,
            translation_style=series.translation_style,
            translation_register=series.translation_register,
            warnings=warnings,
            pending_async_extractions=pending_extractions,
        )
        imported += 1

    series.updated_at = utcnow()
    db.commit()
    for proj_id, job_id, sub_idx in pending_extractions:
        try:
            dispatch_extraction_task(project_id=proj_id, job_id=job_id, subtitle_index=sub_idx)
        except Exception:
            warnings.append("Impossible de lancer la file d'extraction arrière-plan (Redis/Celery).")
    db.refresh(series)
    return LibraryImportFolderResponse(
        series=build_series_detail(db, series),
        imported_count=imported,
        skipped_count=skipped,
        warnings=warnings,
    )


@router.post("/import-files", response_model=LibraryImportFilesResponse)
def import_library_files(
    payload: LibraryImportFilesRequest,
    db: Session = Depends(get_db),
) -> LibraryImportFilesResponse:
    """Zero-copy import of one or more chosen video files from the local Videos library."""
    series: Series | None = None
    if payload.series_id is not None:
        series = db.get(Series, payload.series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="Série cible introuvable.")
    elif payload.create_series_name and payload.create_series_name.strip():
        series = Series(
            name=payload.create_series_name.strip()[:255],
            source_language=payload.source_language.strip().lower(),
            target_language=payload.target_language.strip().lower(),
            translation_style=payload.translation_style,
            translation_register=payload.translation_register,
        )
        db.add(series)
        db.flush()

    created_projects: list[Project] = []
    warnings: list[str] = []
    pending_extractions: list[tuple[uuid.UUID, uuid.UUID, int]] = []
    next_ep_fallback = 1
    if series is not None:
        next_ep_fallback = (
            db.scalar(select(func.count(Project.id)).where(Project.series_id == series.id)) or 0
        ) + 1

    for raw_rel in payload.file_paths:
        root, vf = _safe_resolve_library_path(raw_rel)
        if not vf.exists() or not vf.is_file() or vf.suffix.lower() not in ALLOWED_VIDEO_EXTENSIONS:
            warnings.append(f"{raw_rel} ignoré (vidéo introuvable ou format non supporté).")
            continue
        ep_num = parse_episode_number(vf.name) or (next_ep_fallback if series else None)
        if ep_num is not None:
            next_ep_fallback = max(next_ep_fallback + 1, ep_num + 1)

        proj = _link_library_video_as_project(
            db,
            root=root,
            video_file=vf,
            series=series,
            episode_number=ep_num,
            source_language=series.source_language if series else payload.source_language.strip().lower(),
            target_language=series.target_language if series else payload.target_language.strip().lower(),
            translation_style=series.translation_style if series else payload.translation_style,
            translation_register=series.translation_register if series else payload.translation_register,
            warnings=warnings,
            pending_async_extractions=pending_extractions,
        )
        created_projects.append(proj)

    if series is not None:
        series.updated_at = utcnow()
    db.commit()
    for proj_id, job_id, sub_idx in pending_extractions:
        try:
            dispatch_extraction_task(project_id=proj_id, job_id=job_id, subtitle_index=sub_idx)
        except Exception:
            warnings.append("Impossible de lancer la file d'extraction arrière-plan (Redis/Celery).")

    return LibraryImportFilesResponse(
        series=build_series_detail(db, series) if series is not None else None,
        projects=[to_project_read(db, p) for p in created_projects],
        imported_count=len(created_projects),
        warnings=warnings,
    )
