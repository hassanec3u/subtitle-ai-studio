from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AIProviderRead(BaseModel):
    provider_name: str
    display_name: str
    vendor: str
    description: str
    active: bool
    has_api_key: bool
    masked_api_key: str | None = None
    default_model: str
    selected_model: str
    available_models: list[str]
    supports_transcription: bool
    configuration: dict[str, Any] = Field(default_factory=dict)
    connection_status: str
    docs_url: str
    updated_at: datetime | None = None


class AIProviderUpdate(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    active: bool | None = None
    selected_model: str | None = Field(default=None, min_length=1, max_length=128)
    configuration: dict[str, Any] | None = None


class AIProviderToggle(BaseModel):
    active: bool


class AIProviderTestResponse(BaseModel):
    provider_name: str
    ok: bool
    status: str
    message: str
    phase_notice: str | None = None
