from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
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
    TranslationRegister,
    TranslationStyle,
)
from app.providers.catalog import PROVIDER_CATALOG
from app.schemas import ProjectCreate, ProjectRead, ProjectUpdate, SrtImportResponse
from app.services.subtitle import (
    SrtParseError,
    cleanup_project_storage,
    parse_srt_bytes,
    sanitize_filename,
    save_project_upload,
)

router = APIRouter(prefix="/projects", tags=["Projects"])


def to_project_read(db: Session, project: Project) -> ProjectRead:
    subtitle_count = db.scalar(
        select(func.count(SubtitleEntry.id)).where(SubtitleEntry.project_id == project.id)
    ) or 0
    translated_count = db.scalar(
        select(func.count(SubtitleEntry.id)).where(
            SubtitleEntry.project_id == project.id,
            SubtitleEntry.translated_text != "",
        )
    ) or 0

    series_name: str | None = None
    prev_ep_id: uuid.UUID | None = None
    prev_ep_name: str | None = None
    next_ep_id: uuid.UUID | None = None
    next_ep_name: str | None = None
    effective_bible = project.translation_bible or ""

    if project.series_id is not None:
        series = db.get(Series, project.series_id)
        if series is not None:
            series_name = series.name
            if not effective_bible.strip() and series.translation_bible:
                effective_bible = series.translation_bible
            siblings = list(
                db.scalars(
                    select(Project)
                    .where(Project.series_id == series.id)
                    .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
                ).all()
            )
            idx = next((i for i, ep in enumerate(siblings) if ep.id == project.id), None)
            if idx is not None:
                if idx > 0:
                    prev_ep_id = siblings[idx - 1].id
                    prev_ep_name = siblings[idx - 1].name
                if idx + 1 < len(siblings):
                    next_ep_id = siblings[idx + 1].id
                    next_ep_name = siblings[idx + 1].name

    return ProjectRead(
        id=project.id,
        series_id=project.series_id,
        series_name=series_name,
        episode_number=project.episode_number,
        is_linked_library=bool(project.external_media_path),
        prev_episode_id=prev_ep_id,
        prev_episode_name=prev_ep_name,
        next_episode_id=next_ep_id,
        next_episode_name=next_ep_name,
        name=project.name,
        source_file=project.source_file,
        source_type=project.source_type,
        source_language=project.source_language,
        target_language=project.target_language,
        ai_provider=project.ai_provider,
        translation_style=project.translation_style,
        translation_register=project.translation_register,
        translation_bible=effective_bible,
        status=project.status,
        subtitle_count=subtitle_count,
        translated_count=translated_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("", response_model=list[ProjectRead])
def list_projects(
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    series_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ProjectRead]:
    stmt = select(Project)
    if status_filter is not None:
        stmt = stmt.where(Project.status == status_filter)
    if series_id is not None:
        stmt = stmt.where(Project.series_id == series_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Project.name.ilike(pattern) | Project.source_file.ilike(pattern)
        )
    stmt = stmt.order_by(Project.updated_at.desc())
    projects = db.scalars(stmt).all()
    return [to_project_read(db, project) for project in projects]


@router.post(
    "/import-srt",
    response_model=SrtImportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_srt_project(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    source_language: str = Form(default="auto"),
    target_language: str = Form(default="fr"),
    ai_provider: str = Form(default="openai"),
    translation_style: TranslationStyle = Form(default=TranslationStyle.NATURAL),
    translation_register: TranslationRegister = Form(default=TranslationRegister.NEUTRAL),
    db: Session = Depends(get_db),
) -> SrtImportResponse:
    settings = get_settings()

    if ai_provider not in PROVIDER_CATALOG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Fournisseur IA inconnu : '{ai_provider}'.",
        )

    original_filename = file.filename or "subtitles.srt"
    if not original_filename.lower().endswith(".srt"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format non supporté. Seuls les fichiers .srt sont acceptés.",
        )

    max_bytes = settings.max_srt_size_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Le fichier dépasse la taille maximale autorisée ({settings.max_srt_size_mb} Mo).",
        )

    try:
        parsed = parse_srt_bytes(raw_bytes)
    except SrtParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    safe_filename = sanitize_filename(original_filename)
    resolved_name = (name or "").strip() or Path(safe_filename).stem
    resolved_source_lang = (
        parsed.detected_language
        if source_language.strip().lower() in ("", "auto")
        else source_language.strip().lower()
    )

    project = Project(
        name=resolved_name[:255],
        source_file=safe_filename,
        source_type=ProjectSourceType.SRT,
        source_language=resolved_source_lang,
        target_language=target_language.strip().lower() or "fr",
        ai_provider=ai_provider,
        translation_style=translation_style,
        translation_register=translation_register,
        status=ProjectStatus.PENDING,
    )
    db.add(project)
    db.flush()

    try:
        save_project_upload(project.id, safe_filename, raw_bytes)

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
            error_message=None,
        )
        db.add(job)
        db.commit()
        db.refresh(project)
    except Exception:
        db.rollback()
        cleanup_project_storage(project.id)
        raise

    return SrtImportResponse(
        project=to_project_read(db, project),
        subtitle_count=len(parsed.cues),
        detected_language=parsed.detected_language,
        encoding_used=parsed.encoding_used,
        overlap_count=parsed.overlap_count,
        total_duration_ms=parsed.total_duration_ms,
        warnings=parsed.warnings,
    )


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
) -> ProjectRead:
    if payload.ai_provider not in PROVIDER_CATALOG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Fournisseur IA inconnu : '{payload.ai_provider}'.",
        )

    project = Project(
        name=payload.name.strip(),
        source_file=payload.source_file.strip(),
        source_type=payload.source_type,
        source_language=payload.source_language.strip().lower(),
        target_language=payload.target_language.strip().lower(),
        ai_provider=payload.ai_provider,
        translation_style=payload.translation_style,
        translation_register=payload.translation_register,
        series_id=payload.series_id,
        episode_number=payload.episode_number,
        status=ProjectStatus.PENDING,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return to_project_read(db, project)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(project_id: uuid.UUID, db: Session = Depends(get_db)) -> ProjectRead:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )
    return to_project_read(db, project)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
) -> ProjectRead:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )

    update_data = payload.model_dump(exclude_unset=True)
    if "ai_provider" in update_data and update_data["ai_provider"] not in PROVIDER_CATALOG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Fournisseur IA inconnu : '{update_data['ai_provider']}'.",
        )

    for key, value in update_data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(project, key, value)

    # Keep shared Series Bible in sync when editing translation_bible from an episode in a Series
    if "translation_bible" in update_data and project.series_id is not None:
        series = db.get(Series, project.series_id)
        if series is not None:
            series.translation_bible = project.translation_bible

    db.commit()
    db.refresh(project)
    return to_project_read(db, project)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_project(project_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )
    db.delete(project)
    db.commit()
    cleanup_project_storage(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
