from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SYSTEM_PROMPT = (
    "Tu es un traducteur professionnel spécialisé dans les sous-titres audiovisuels.\n\n"
    "Tu traduis les dialogues anglais vers un français naturel, fluide et adapté au contexte.\n\n"
    "Tu dois préserver le sens, le ton, les émotions, les intentions et les particularités des personnages.\n\n"
    "Tu évites les traductions littérales maladroites.\n\n"
    "Tu respectes les contraintes de longueur des sous-titres.\n\n"
    "Tu ne modifies jamais les identifiants ni les timestamps.\n\n"
    "Tu retournes uniquement le contenu structuré demandé, sans commentaire supplémentaire."
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_debug: bool = True
    project_name: str = "Subtitle AI Studio"
    api_v1_prefix: str = "/api/v1"

    # Database & async workers
    database_url: str = "sqlite:///./subtitle_studio_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Security
    encryption_key: str = ""

    # Storage & upload limits
    storage_root: Path = Path("../storage")
    media_library_root: Path = Path("/media_library")
    media_library_host_path: str = ""
    max_srt_size_mb: int = 10
    max_video_size_mb: int = 2048
    max_video_duration_seconds: int = 14400
    playback_cache_max_files: int = 5
    playback_cache_ttl_hours: int = 48
    playback_cache_max_source_mb: int = 5120
    async_extract_threshold_mb: int = 1536

    # Whisper-compatible transcription settings
    whisper_api_base_url: str = "https://api.openai.com/v1"
    whisper_api_key: str = ""
    whisper_model: str = "whisper-1"

    # CORS
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @field_validator("storage_root", "media_library_root", mode="before")
    @classmethod
    def _parse_storage_root(cls, value: str | Path) -> Path:
        return Path(value)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
