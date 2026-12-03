from __future__ import annotations

import uuid

from app.core.database import SessionLocal
from app.services.translation import run_project_translation_job
from app.workers.celery_app import celery_app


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
