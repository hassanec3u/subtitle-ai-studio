from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.settings import get_or_create_settings
from app.api.v1.subtitles import _annotate_entries
from app.models import (
    JobStatus,
    JobType,
    ProcessingJob,
    Project,
    ProjectStatus,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.providers import ProviderAuthError, ProviderError, ProviderRateLimitError
from app.schemas import (
    GenerateBibleRequest,
    ProcessingJobRead,
    ProjectCostEstimateRead,
    ProjectTranslateRequest,
    SingleRetranslateRequest,
    SubtitleEntryRead,
    TranslationBibleResponse,
)
from app.services.translation import (
    TranslationSetupError,
    estimate_project_translation_cost,
    generate_project_translation_bible,
    resolve_configured_provider,
    retranslate_single_entry,
)
from app.workers.tasks import translate_project_task

router = APIRouter(prefix="/projects/{project_id}", tags=["Translation"])


def dispatch_translation_task(
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    mode: str,
    provider_override: str | None,
    model_override: str | None,
    use_two_pass: bool,
    entry_ids: list[uuid.UUID] | None,
) -> None:
    """Thin dispatcher wrapper so tests can cleanly intercept Celery scheduling."""
    translate_project_task.delay(
        str(project_id),
        str(job_id),
        mode=mode,
        provider_override=provider_override,
        model_override=model_override,
        use_two_pass=use_two_pass,
        entry_ids=[str(eid) for eid in entry_ids] if entry_ids else None,
    )


@router.get("/cost-estimate", response_model=ProjectCostEstimateRead)
def get_project_cost_estimate(
    project_id: uuid.UUID,
    provider: str | None = Query(default=None),
    model: str | None = Query(default=None),
    mode: str = Query(default="resume", pattern="^(resume|all)$"),
    use_two_pass: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> ProjectCostEstimateRead:
    """Estimate token volume, duration, and USD/EUR translation cost across AI models for this project."""
    try:
        result = estimate_project_translation_cost(
            db=db,
            project_id=project_id,
            provider_override=provider,
            model_override=model,
            mode=mode,
            use_two_pass=use_two_pass,
        )
    except TranslationSetupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ProjectCostEstimateRead(**result)


@router.post("/bible/generate", response_model=TranslationBibleResponse)
def generate_bible(
    project_id: uuid.UUID,
    payload: GenerateBibleRequest | None = None,
    db: Session = Depends(get_db),
) -> TranslationBibleResponse:
    """Pass 1 on demand: analyze full script to build characters, tu/vous rules, and glossary."""
    try:
        bible = generate_project_translation_bible(
            db=db,
            project_id=project_id,
            provider_override=payload.ai_provider if payload else None,
            model_override=payload.model if payload else None,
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


@router.post(
    "/translate",
    response_model=ProcessingJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_project_translation(
    project_id: uuid.UUID,
    payload: ProjectTranslateRequest,
    db: Session = Depends(get_db),
) -> ProcessingJobRead:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )

    subtitle_count = db.scalar(
        select(func.count(SubtitleEntry.id)).where(SubtitleEntry.project_id == project_id)
    ) or 0
    if subtitle_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aucun sous-titre n'est présent dans ce projet.",
        )

    active_job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.project_id == project_id,
            ProcessingJob.job_type == JobType.TRANSLATION,
            ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
        )
    )
    if active_job is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une traduction est déjà en cours pour ce projet.",
        )

    target_provider = payload.ai_provider or project.ai_provider
    try:
        resolve_configured_provider(
            db,
            target_provider,
            require_active=True,
            model_override=payload.model,
        )
    except TranslationSetupError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if payload.ai_provider and payload.ai_provider != project.ai_provider:
        project.ai_provider = payload.ai_provider

    job = ProcessingJob(
        project_id=project.id,
        job_type=JobType.TRANSLATION,
        status=JobStatus.QUEUED,
        progress=0,
        error_message=None,
    )
    project.status = ProjectStatus.PROCESSING
    project.updated_at = utcnow()
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        dispatch_translation_task(
            project_id=project.id,
            job_id=job.id,
            mode=payload.mode,
            provider_override=target_provider,
            model_override=payload.model,
            use_two_pass=payload.use_two_pass,
            entry_ids=payload.entry_ids,
        )
    except Exception as exc:
        job.status = JobStatus.FAILED
        job.error_message = f"Impossible de planifier la tâche Celery : {exc}"
        project.status = ProjectStatus.ERROR
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La file asynchrone Celery/Redis est indisponible.",
        ) from exc

    return ProcessingJobRead(
        id=job.id,
        project_id=job.project_id,
        project_name=project.name,
        job_type=job.job_type,
        status=job.status,
        progress=job.progress,
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.post(
    "/subtitles/{entry_id}/retranslate",
    response_model=SubtitleEntryRead,
)
def retranslate_subtitle_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: SingleRetranslateRequest | None = None,
    db: Session = Depends(get_db),
) -> SubtitleEntryRead:
    provider_override = payload.ai_provider if payload else None
    model_override = payload.model if payload else None
    try:
        retranslate_single_entry(
            db=db,
            project_id=project_id,
            entry_id=entry_id,
            provider_override=provider_override,
            model_override=model_override,
        )
    except TranslationSetupError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ProviderAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except ProviderRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except ProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    studio_settings = get_or_create_settings(db)
    all_entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    annotated, _stats = _annotate_entries(all_entries, studio_settings.max_chars_per_line)
    for item in annotated:
        if item.id == entry_id:
            return item

    raise HTTPException(status_code=404, detail="Sous-titre introuvable après retraduction.")
