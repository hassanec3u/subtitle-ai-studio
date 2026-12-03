from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    dashboard,
    export,
    health,
    jobs,
    projects,
    providers,
    settings,
    subtitles,
    translation,
    video,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(projects.router)
api_router.include_router(subtitles.router)
api_router.include_router(export.router)
api_router.include_router(translation.router)
api_router.include_router(video.router)
api_router.include_router(providers.router)
api_router.include_router(jobs.router)
api_router.include_router(settings.router)
