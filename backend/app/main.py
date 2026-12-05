from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.providers import ensure_default_providers
from app.api.v1.router import api_router
from app.api.v1.settings import get_or_create_settings
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.services.video import prune_playback_cache
import app.models  # noqa: F401 - register models


def bootstrap_storage() -> None:
    settings = get_settings()
    for subdir in ("uploads", "audio", "exports"):
        (settings.storage_root / subdir).mkdir(parents=True, exist_ok=True)
    prune_playback_cache(purge_all_tmp=True)


def bootstrap_database() -> None:
    """Create tables if needed in local dev and seed catalog/settings rows."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_default_providers(db)
        get_or_create_settings(db)
    finally:
        db.close()


async def _periodic_playback_cache_cleanup() -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            prune_playback_cache()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap_storage()
    bootstrap_database()
    cleanup_task = asyncio.create_task(_periodic_playback_cache_cleanup())
    try:
        yield
    finally:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.project_name,
        version="1.0.0",
        description="API backend de Subtitle AI Studio — gestion des projets, sous-titres, moteurs IA et tâches asynchrones.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/", tags=["Root"])
    def root() -> dict[str, str]:
        return {
            "name": settings.project_name,
            "docs": "/docs",
            "health": f"{settings.api_v1_prefix}/health",
        }

    return app


app = create_app()
