from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from app.models import Project, Series, TokenUsageLog
from app.providers.base import TokenUsageSnapshot

logger = logging.getLogger(__name__)


def compute_usage_cost(
    *,
    provider: str,
    model: str,
    prompt_tokens: int,
    cached_tokens: int,
    completion_tokens: int,
) -> tuple[float, float, float]:
    """Compute exact (cost_usd, cost_eur, cache_savings_usd) for a single API call."""
    from app.services.translation.cost_estimator import USD_TO_EUR, resolve_model_pricing

    pricing = resolve_model_pricing(provider, model)
    safe_cached = max(0, min(cached_tokens, prompt_tokens))
    uncached_prompt = max(0, prompt_tokens - safe_cached)
    cached_rate = (
        pricing.cached_input_per_1m
        if pricing.cached_input_per_1m is not None
        else pricing.input_per_1m
    )

    cost_usd = (
        (uncached_prompt * pricing.input_per_1m)
        + (safe_cached * cached_rate)
        + (max(0, completion_tokens) * pricing.output_per_1m)
    ) / 1_000_000.0

    full_input_usd = (max(0, prompt_tokens) * pricing.input_per_1m) / 1_000_000.0
    actual_input_usd = (
        (uncached_prompt * pricing.input_per_1m) + (safe_cached * cached_rate)
    ) / 1_000_000.0
    cache_savings_usd = max(0.0, full_input_usd - actual_input_usd)

    cost_usd_r = round(cost_usd, 8)
    cost_eur_r = round(cost_usd * USD_TO_EUR, 8)
    savings_r = round(cache_savings_usd, 8)
    return cost_usd_r, cost_eur_r, savings_r


def record_token_usage(
    db: Session,
    *,
    usage: TokenUsageSnapshot | None,
    provider: str,
    fallback_model: str,
    operation: str,
    cues_count: int = 0,
    project: Project | None = None,
    series: Series | None = None,
    job_id: uuid.UUID | None = None,
    is_estimated: bool = False,
) -> TokenUsageLog | None:
    """Persist an exact TokenUsageLog row for an upstream OpenAI call (non-fatal if empty)."""
    if usage is None or (usage.prompt_tokens == 0 and usage.completion_tokens == 0 and usage.total_tokens == 0):
        return None

    model_name = (usage.model_used or fallback_model or "gpt-6-luna").strip()
    cost_usd, cost_eur, cache_savings_usd = compute_usage_cost(
        provider=provider,
        model=model_name,
        prompt_tokens=usage.prompt_tokens,
        cached_tokens=usage.cached_tokens,
        completion_tokens=usage.completion_tokens,
    )

    resolved_series = series
    if resolved_series is None and project is not None and project.series_id is not None:
        resolved_series = db.get(Series, project.series_id)

    row = TokenUsageLog(
        project_id=project.id if project is not None else None,
        series_id=resolved_series.id if resolved_series is not None else (project.series_id if project else None),
        job_id=job_id,
        project_name_snapshot=(project.name if project is not None else (resolved_series.name if resolved_series else ""))[:255],
        series_name_snapshot=(resolved_series.name[:255] if resolved_series is not None else None),
        provider=provider,
        model=model_name[:128],
        operation=operation[:32],
        cues_count=max(0, int(cues_count)),
        prompt_tokens=usage.prompt_tokens,
        cached_tokens=usage.cached_tokens,
        completion_tokens=usage.completion_tokens,
        reasoning_tokens=usage.reasoning_tokens,
        total_tokens=usage.total_tokens or (usage.prompt_tokens + usage.completion_tokens),
        cost_usd=cost_usd,
        cost_eur=cost_eur,
        cache_savings_usd=cache_savings_usd,
        duration_ms=usage.duration_ms,
        is_estimated=is_estimated,
    )
    try:
        db.add(row)
        return row
    except Exception as exc:
        logger.warning("Failed to stage TokenUsageLog row: %s", exc)
        return None
