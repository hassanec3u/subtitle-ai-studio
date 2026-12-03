from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class ProjectTranslateRequest(BaseModel):
    mode: Literal["resume", "all"] = "resume"
    ai_provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, min_length=1, max_length=128)
    use_two_pass: bool = True
    entry_ids: list[uuid.UUID] | None = None


class SingleRetranslateRequest(BaseModel):
    ai_provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, min_length=1, max_length=128)


class GenerateBibleRequest(BaseModel):
    ai_provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, min_length=1, max_length=128)


class TranslationBibleResponse(BaseModel):
    translation_bible: str


class ModelCostEstimateRead(BaseModel):
    provider_name: str
    provider_label: str
    model: str
    tier: str
    notes: str
    pricing_known: bool
    provider_active: bool
    is_selected: bool
    input_price_per_1m: float
    output_price_per_1m: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    estimated_cost_eur: float
    estimated_cost_cached_usd: float
    estimated_cost_cached_eur: float
    estimated_duration_seconds: int


class ProjectCostEstimateRead(BaseModel):
    project_id: uuid.UUID
    project_name: str
    mode: Literal["resume", "all"]
    use_two_pass: bool
    has_existing_bible: bool
    includes_pass1_bible: bool
    total_cues: int
    translated_cues: int
    cues_to_translate: int
    batch_size: int
    batch_count: int
    total_source_chars: int
    pass1_input_tokens: int
    pass1_output_tokens: int
    pass2_input_tokens: int
    pass2_output_tokens: int
    selected: ModelCostEstimateRead
    comparisons: list[ModelCostEstimateRead]
