from __future__ import annotations

from pydantic import BaseModel

from app.schemas.project import ProjectRead


class DashboardStats(BaseModel):
    total_projects: int
    translated_files: int
    pending_projects: int
    processing_projects: int
    completed_projects: int
    error_projects: int
    configured_providers: int


class DashboardSummary(BaseModel):
    stats: DashboardStats
    recent_projects: list[ProjectRead]
