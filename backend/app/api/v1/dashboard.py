from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import AIProvider, Project, ProjectStatus, SubtitleEntry
from app.schemas import DashboardStats, DashboardSummary, ProjectRead

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


def _serialize_project(db: Session, project: Project) -> ProjectRead:
    subtitle_count = db.scalar(
        select(func.count(SubtitleEntry.id)).where(SubtitleEntry.project_id == project.id)
    ) or 0
    translated_count = db.scalar(
        select(func.count(SubtitleEntry.id)).where(
            SubtitleEntry.project_id == project.id,
            SubtitleEntry.translated_text != "",
        )
    ) or 0
    return ProjectRead(
        id=project.id,
        name=project.name,
        source_file=project.source_file,
        source_type=project.source_type,
        source_language=project.source_language,
        target_language=project.target_language,
        ai_provider=project.ai_provider,
        translation_style=project.translation_style,
        translation_register=project.translation_register,
        translation_bible=project.translation_bible or "",
        status=project.status,
        subtitle_count=subtitle_count,
        translated_count=translated_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    total_projects = db.scalar(select(func.count(Project.id))) or 0
    pending_projects = db.scalar(
        select(func.count(Project.id)).where(Project.status == ProjectStatus.PENDING)
    ) or 0
    processing_projects = db.scalar(
        select(func.count(Project.id)).where(Project.status == ProjectStatus.PROCESSING)
    ) or 0
    completed_projects = db.scalar(
        select(func.count(Project.id)).where(Project.status == ProjectStatus.COMPLETED)
    ) or 0
    error_projects = db.scalar(
        select(func.count(Project.id)).where(Project.status == ProjectStatus.ERROR)
    ) or 0
    configured_providers = db.scalar(
        select(func.count(AIProvider.id)).where(
            AIProvider.active.is_(True),
            AIProvider.encrypted_api_key != "",
        )
    ) or 0

    recent_rows = db.scalars(
        select(Project).order_by(Project.updated_at.desc()).limit(6)
    ).all()

    return DashboardSummary(
        stats=DashboardStats(
            total_projects=total_projects,
            translated_files=completed_projects,
            pending_projects=pending_projects,
            processing_projects=processing_projects,
            completed_projects=completed_projects,
            error_projects=error_projects,
            configured_providers=configured_providers,
        ),
        recent_projects=[_serialize_project(db, project) for project in recent_rows],
    )
