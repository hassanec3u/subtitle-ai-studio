from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import JobStatus, ProcessingJob, Project
from app.schemas import ProcessingJobRead

router = APIRouter(prefix="/jobs", tags=["Processing Jobs"])


@router.get("", response_model=list[ProcessingJobRead])
def list_jobs(
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    project_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ProcessingJobRead]:
    stmt = (
        select(ProcessingJob, Project.name)
        .join(Project, Project.id == ProcessingJob.project_id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(limit)
    )
    if status_filter is not None:
        stmt = stmt.where(ProcessingJob.status == status_filter)
    if project_id is not None:
        stmt = stmt.where(ProcessingJob.project_id == project_id)

    rows = db.execute(stmt).all()
    return [
        ProcessingJobRead(
            id=job.id,
            project_id=job.project_id,
            project_name=project_name,
            job_type=job.job_type,
            status=job.status,
            progress=job.progress,
            error_message=job.error_message,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )
        for job, project_name in rows
    ]


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> Response:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tâche introuvable.",
        )
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Impossible de supprimer une tâche en cours d'exécution.",
        )
    db.delete(job)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("")
def clear_finished_jobs(db: Session = Depends(get_db)) -> dict[str, int]:
    """Delete all completed, failed, or cancelled jobs from history."""
    result = db.execute(
        delete(ProcessingJob).where(
            ProcessingJob.status.in_(
                [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]
            )
        )
    )
    db.commit()
    return {"deleted_count": int(result.rowcount or 0)}
