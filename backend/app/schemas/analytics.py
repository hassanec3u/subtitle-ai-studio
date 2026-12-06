from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AnalyticsSummaryKPI(BaseModel):
    total_cost_usd: float = 0.0
    total_cost_eur: float = 0.0
    exact_cost_usd: float = 0.0
    estimated_cost_usd: float = 0.0
    cache_savings_usd: float = 0.0
    cache_savings_eur: float = 0.0
    total_tokens: int = 0
    prompt_tokens: int = 0
    uncached_prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cache_hit_rate_pct: float = 0.0
    total_calls: int = 0
    total_cues: int = 0
    avg_cost_per_1k_cues_usd: float = 0.0
    avg_tokens_per_cue: float = 0.0
    avg_latency_ms: int = 0


class DailyUsagePoint(BaseModel):
    date: str
    calls: int
    cues: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    cost_eur: float


class ModelUsageBreakdown(BaseModel):
    model: str
    calls: int
    cues: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    total_tokens: int
    cost_usd: float
    cost_eur: float
    cache_savings_usd: float
    share_pct: float
    input_per_1m: float
    output_per_1m: float
    cached_input_per_1m: float | None = None


class OperationUsageBreakdown(BaseModel):
    operation: str
    label: str
    calls: int
    cues: int
    total_tokens: int
    cost_usd: float
    cost_eur: float
    share_pct: float


class ProjectUsageBreakdown(BaseModel):
    project_id: uuid.UUID | None
    project_name: str
    series_id: uuid.UUID | None = None
    series_name: str | None = None
    models: list[str] = Field(default_factory=list)
    calls: int
    cues: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    cost_eur: float
    cache_savings_usd: float
    is_estimated_only: bool = False
    last_activity: datetime


class SeriesUsageBreakdown(BaseModel):
    series_id: uuid.UUID | None
    series_name: str
    episode_count: int
    calls: int
    cues: int
    total_tokens: int
    cached_tokens: int
    cost_usd: float
    cost_eur: float
    avg_cost_per_episode_usd: float


class TokenUsageCallRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None
    project_name: str
    series_id: uuid.UUID | None
    series_name: str | None
    provider: str
    model: str
    operation: str
    operation_label: str
    cues_count: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    total_tokens: int
    cost_usd: float
    cost_eur: float
    cache_savings_usd: float
    duration_ms: int
    is_estimated: bool
    created_at: datetime


class AnalyticsOverviewResponse(BaseModel):
    period: str
    usd_to_eur: float
    summary: AnalyticsSummaryKPI
    daily: list[DailyUsagePoint] = Field(default_factory=list)
    by_model: list[ModelUsageBreakdown] = Field(default_factory=list)
    by_operation: list[OperationUsageBreakdown] = Field(default_factory=list)
    by_series: list[SeriesUsageBreakdown] = Field(default_factory=list)
    by_project: list[ProjectUsageBreakdown] = Field(default_factory=list)
    recent_calls: list[TokenUsageCallRead] = Field(default_factory=list)
    available_models: list[str] = Field(default_factory=list)
    untracked_legacy_projects: int = 0
    has_estimated_rows: bool = False


class BackfillLegacyResponse(BaseModel):
    backfilled_projects: int
    estimated_total_usd: float
    estimated_total_eur: float
