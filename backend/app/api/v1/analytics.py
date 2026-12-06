from __future__ import annotations

import csv
import io
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import AIProvider, Project, Series, SubtitleEntry, TokenUsageLog
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    AnalyticsSummaryKPI,
    BackfillLegacyResponse,
    DailyUsagePoint,
    ModelUsageBreakdown,
    OperationUsageBreakdown,
    ProjectUsageBreakdown,
    SeriesUsageBreakdown,
    TokenUsageCallRead,
)
from app.services.translation.cost_estimator import (
    USD_TO_EUR,
    estimate_project_translation_cost,
    resolve_model_pricing,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])

OPERATION_LABELS: dict[str, str] = {
    "batch_translation": "Traduction (Passe 2 · Lots)",
    "bible_pass": "Bible de projet (Passe 1)",
    "series_bible": "Bible de série partagée",
    "single_retranslate": "Retraduction d'une ligne",
    "historical_estimate": "Historique antérieur (estimé)",
}


def _period_cutoff(period: str) -> datetime | None:
    now = datetime.now(timezone.utc)
    if period == "7d":
        return now - timedelta(days=7)
    if period == "30d":
        return now - timedelta(days=30)
    if period == "90d":
        return now - timedelta(days=90)
    return None


def _count_untracked_legacy_projects(db: Session) -> list[Project]:
    """Return projects that already have translated cues but zero rows in token_usage_logs."""
    logged_ids = {
        pid
        for pid in db.scalars(
            select(TokenUsageLog.project_id).where(TokenUsageLog.project_id.is_not(None)).distinct()
        ).all()
        if pid is not None
    }
    projects_with_translations = list(
        db.scalars(
            select(Project)
            .join(SubtitleEntry, SubtitleEntry.project_id == Project.id)
            .where(func.length(func.trim(SubtitleEntry.translated_text)) > 0)
            .group_by(Project.id)
        ).all()
    )
    return [p for p in projects_with_translations if p.id not in logged_ids]


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def get_analytics_overview(
    period: Literal["all", "7d", "30d", "90d"] = Query(default="all"),
    model: str | None = Query(default=None),
    series_id: uuid.UUID | None = Query(default=None),
    include_estimated: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewResponse:
    """Comprehensive token usage and cost analytics across all OpenAI GPT-6 calls."""
    all_models = sorted(
        {m for m in db.scalars(select(TokenUsageLog.model).distinct()).all() if m}
    )
    has_estimated = bool(
        db.scalar(
            select(func.count(TokenUsageLog.id)).where(TokenUsageLog.is_estimated.is_(True))
        )
        or 0
    )

    stmt = select(TokenUsageLog)
    cutoff = _period_cutoff(period)
    if cutoff is not None:
        stmt = stmt.where(TokenUsageLog.created_at >= cutoff)
    if model and model.strip() and model != "all":
        stmt = stmt.where(TokenUsageLog.model == model.strip())
    if series_id is not None:
        stmt = stmt.where(TokenUsageLog.series_id == series_id)
    if not include_estimated:
        stmt = stmt.where(TokenUsageLog.is_estimated.is_(False))

    rows = list(db.scalars(stmt.order_by(TokenUsageLog.created_at.desc())).all())

    # Aggregate summary KPIs
    total_cost_usd = 0.0
    exact_cost_usd = 0.0
    estimated_cost_usd = 0.0
    cache_savings_usd = 0.0
    prompt_tokens = 0
    cached_tokens = 0
    completion_tokens = 0
    reasoning_tokens = 0
    total_tokens = 0
    total_cues = 0
    latency_sum = 0
    latency_count = 0

    daily_acc: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {
            "calls": 0,
            "cues": 0,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
        }
    )
    model_acc: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {
            "calls": 0,
            "cues": 0,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "cache_savings_usd": 0.0,
        }
    )
    op_acc: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {"calls": 0, "cues": 0, "total_tokens": 0, "cost_usd": 0.0}
    )
    proj_acc: dict[str, dict[str, object]] = {}
    series_acc: dict[str, dict[str, object]] = {}

    for r in rows:
        total_cost_usd += r.cost_usd
        if r.is_estimated:
            estimated_cost_usd += r.cost_usd
        else:
            exact_cost_usd += r.cost_usd
        cache_savings_usd += r.cache_savings_usd
        prompt_tokens += r.prompt_tokens
        cached_tokens += r.cached_tokens
        completion_tokens += r.completion_tokens
        reasoning_tokens += r.reasoning_tokens
        total_tokens += r.total_tokens
        if r.operation in ("batch_translation", "single_retranslate", "historical_estimate"):
            total_cues += r.cues_count
        if r.duration_ms > 0:
            latency_sum += r.duration_ms
            latency_count += 1

        day_key = r.created_at.strftime("%Y-%m-%d")
        d = daily_acc[day_key]
        d["calls"] = int(d["calls"]) + 1
        d["cues"] = int(d["cues"]) + (
            r.cues_count if r.operation in ("batch_translation", "single_retranslate", "historical_estimate") else 0
        )
        d["prompt_tokens"] = int(d["prompt_tokens"]) + r.prompt_tokens
        d["cached_tokens"] = int(d["cached_tokens"]) + r.cached_tokens
        d["completion_tokens"] = int(d["completion_tokens"]) + r.completion_tokens
        d["total_tokens"] = int(d["total_tokens"]) + r.total_tokens
        d["cost_usd"] = float(d["cost_usd"]) + r.cost_usd

        m = model_acc[r.model]
        m["calls"] = int(m["calls"]) + 1
        m["cues"] = int(m["cues"]) + r.cues_count
        m["prompt_tokens"] = int(m["prompt_tokens"]) + r.prompt_tokens
        m["cached_tokens"] = int(m["cached_tokens"]) + r.cached_tokens
        m["completion_tokens"] = int(m["completion_tokens"]) + r.completion_tokens
        m["reasoning_tokens"] = int(m["reasoning_tokens"]) + r.reasoning_tokens
        m["total_tokens"] = int(m["total_tokens"]) + r.total_tokens
        m["cost_usd"] = float(m["cost_usd"]) + r.cost_usd
        m["cache_savings_usd"] = float(m["cache_savings_usd"]) + r.cache_savings_usd

        op = op_acc[r.operation]
        op["calls"] = int(op["calls"]) + 1
        op["cues"] = int(op["cues"]) + r.cues_count
        op["total_tokens"] = int(op["total_tokens"]) + r.total_tokens
        op["cost_usd"] = float(op["cost_usd"]) + r.cost_usd

        pkey = str(r.project_id) if r.project_id else f"name:{r.project_name_snapshot or 'Sans projet'}"
        p = proj_acc.get(pkey)
        if p is None:
            p = {
                "project_id": r.project_id,
                "project_name": r.project_name_snapshot or "Projet supprimé",
                "series_id": r.series_id,
                "series_name": r.series_name_snapshot,
                "models": set(),
                "calls": 0,
                "cues": 0,
                "prompt_tokens": 0,
                "cached_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
                "cache_savings_usd": 0.0,
                "all_estimated": True,
                "last_activity": r.created_at,
            }
            proj_acc[pkey] = p
        cast_models = p["models"]
        assert isinstance(cast_models, set)
        cast_models.add(r.model)
        p["calls"] = int(p["calls"]) + 1
        if r.operation in ("batch_translation", "single_retranslate", "historical_estimate"):
            p["cues"] = int(p["cues"]) + r.cues_count
        p["prompt_tokens"] = int(p["prompt_tokens"]) + r.prompt_tokens
        p["cached_tokens"] = int(p["cached_tokens"]) + r.cached_tokens
        p["completion_tokens"] = int(p["completion_tokens"]) + r.completion_tokens
        p["total_tokens"] = int(p["total_tokens"]) + r.total_tokens
        p["cost_usd"] = float(p["cost_usd"]) + r.cost_usd
        p["cache_savings_usd"] = float(p["cache_savings_usd"]) + r.cache_savings_usd
        if not r.is_estimated:
            p["all_estimated"] = False
        if r.created_at > p["last_activity"]:  # type: ignore[operator]
            p["last_activity"] = r.created_at

        skey = str(r.series_id) if r.series_id else "__standalone__"
        s = series_acc.get(skey)
        if s is None:
            s = {
                "series_id": r.series_id,
                "series_name": r.series_name_snapshot or "Projets individuels (hors série)",
                "episodes": set(),
                "calls": 0,
                "cues": 0,
                "total_tokens": 0,
                "cached_tokens": 0,
                "cost_usd": 0.0,
            }
            series_acc[skey] = s
        ep_set = s["episodes"]
        assert isinstance(ep_set, set)
        ep_set.add(pkey)
        s["calls"] = int(s["calls"]) + 1
        if r.operation in ("batch_translation", "single_retranslate", "historical_estimate"):
            s["cues"] = int(s["cues"]) + r.cues_count
        s["total_tokens"] = int(s["total_tokens"]) + r.total_tokens
        s["cached_tokens"] = int(s["cached_tokens"]) + r.cached_tokens
        s["cost_usd"] = float(s["cost_usd"]) + r.cost_usd

    uncached_prompt = max(0, prompt_tokens - cached_tokens)
    cache_hit_pct = round((cached_tokens / prompt_tokens) * 100.0, 1) if prompt_tokens > 0 else 0.0
    avg_cost_1k = round((total_cost_usd / total_cues) * 1000.0, 6) if total_cues > 0 else 0.0
    avg_tok_cue = round(total_tokens / total_cues, 1) if total_cues > 0 else 0.0
    avg_lat = int(round(latency_sum / latency_count)) if latency_count > 0 else 0

    summary = AnalyticsSummaryKPI(
        total_cost_usd=round(total_cost_usd, 6),
        total_cost_eur=round(total_cost_usd * USD_TO_EUR, 6),
        exact_cost_usd=round(exact_cost_usd, 6),
        estimated_cost_usd=round(estimated_cost_usd, 6),
        cache_savings_usd=round(cache_savings_usd, 6),
        cache_savings_eur=round(cache_savings_usd * USD_TO_EUR, 6),
        total_tokens=total_tokens,
        prompt_tokens=prompt_tokens,
        uncached_prompt_tokens=uncached_prompt,
        cached_tokens=cached_tokens,
        completion_tokens=completion_tokens,
        reasoning_tokens=reasoning_tokens,
        cache_hit_rate_pct=cache_hit_pct,
        total_calls=len(rows),
        total_cues=total_cues,
        avg_cost_per_1k_cues_usd=avg_cost_1k,
        avg_tokens_per_cue=avg_tok_cue,
        avg_latency_ms=avg_lat,
    )

    daily = [
        DailyUsagePoint(
            date=day,
            calls=int(vals["calls"]),
            cues=int(vals["cues"]),
            prompt_tokens=int(vals["prompt_tokens"]),
            cached_tokens=int(vals["cached_tokens"]),
            completion_tokens=int(vals["completion_tokens"]),
            total_tokens=int(vals["total_tokens"]),
            cost_usd=round(float(vals["cost_usd"]), 6),
            cost_eur=round(float(vals["cost_usd"]) * USD_TO_EUR, 6),
        )
        for day, vals in sorted(daily_acc.items())
    ]

    by_model = []
    for m_name, vals in sorted(model_acc.items(), key=lambda kv: float(kv[1]["cost_usd"]), reverse=True):
        pricing = resolve_model_pricing("openai", m_name)
        m_cost = float(vals["cost_usd"])
        by_model.append(
            ModelUsageBreakdown(
                model=m_name,
                calls=int(vals["calls"]),
                cues=int(vals["cues"]),
                prompt_tokens=int(vals["prompt_tokens"]),
                cached_tokens=int(vals["cached_tokens"]),
                completion_tokens=int(vals["completion_tokens"]),
                reasoning_tokens=int(vals["reasoning_tokens"]),
                total_tokens=int(vals["total_tokens"]),
                cost_usd=round(m_cost, 6),
                cost_eur=round(m_cost * USD_TO_EUR, 6),
                cache_savings_usd=round(float(vals["cache_savings_usd"]), 6),
                share_pct=round((m_cost / total_cost_usd) * 100.0, 1) if total_cost_usd > 0 else 0.0,
                input_per_1m=pricing.input_per_1m,
                output_per_1m=pricing.output_per_1m,
                cached_input_per_1m=pricing.cached_input_per_1m,
            )
        )

    by_operation = [
        OperationUsageBreakdown(
            operation=op_name,
            label=OPERATION_LABELS.get(op_name, op_name),
            calls=int(vals["calls"]),
            cues=int(vals["cues"]),
            total_tokens=int(vals["total_tokens"]),
            cost_usd=round(float(vals["cost_usd"]), 6),
            cost_eur=round(float(vals["cost_usd"]) * USD_TO_EUR, 6),
            share_pct=round((float(vals["cost_usd"]) / total_cost_usd) * 100.0, 1)
            if total_cost_usd > 0
            else 0.0,
        )
        for op_name, vals in sorted(op_acc.items(), key=lambda kv: float(kv[1]["cost_usd"]), reverse=True)
    ]

    by_project = [
        ProjectUsageBreakdown(
            project_id=p["project_id"],  # type: ignore[arg-type]
            project_name=str(p["project_name"]),
            series_id=p["series_id"],  # type: ignore[arg-type]
            series_name=p["series_name"],  # type: ignore[arg-type]
            models=sorted(p["models"]),  # type: ignore[arg-type]
            calls=int(p["calls"]),
            cues=int(p["cues"]),
            prompt_tokens=int(p["prompt_tokens"]),
            cached_tokens=int(p["cached_tokens"]),
            completion_tokens=int(p["completion_tokens"]),
            total_tokens=int(p["total_tokens"]),
            cost_usd=round(float(p["cost_usd"]), 6),
            cost_eur=round(float(p["cost_usd"]) * USD_TO_EUR, 6),
            cache_savings_usd=round(float(p["cache_savings_usd"]), 6),
            is_estimated_only=bool(p["all_estimated"]),
            last_activity=p["last_activity"],  # type: ignore[arg-type]
        )
        for p in sorted(proj_acc.values(), key=lambda item: float(item["cost_usd"]), reverse=True)
    ]

    by_series = []
    for s in sorted(series_acc.values(), key=lambda item: float(item["cost_usd"]), reverse=True):
        ep_count = len(s["episodes"])  # type: ignore[arg-type]
        s_cost = float(s["cost_usd"])
        by_series.append(
            SeriesUsageBreakdown(
                series_id=s["series_id"],  # type: ignore[arg-type]
                series_name=str(s["series_name"]),
                episode_count=ep_count,
                calls=int(s["calls"]),
                cues=int(s["cues"]),
                total_tokens=int(s["total_tokens"]),
                cached_tokens=int(s["cached_tokens"]),
                cost_usd=round(s_cost, 6),
                cost_eur=round(s_cost * USD_TO_EUR, 6),
                avg_cost_per_episode_usd=round(s_cost / ep_count, 6) if ep_count > 0 else 0.0,
            )
        )

    recent_calls = [
        TokenUsageCallRead(
            id=r.id,
            project_id=r.project_id,
            project_name=r.project_name_snapshot or "Projet",
            series_id=r.series_id,
            series_name=r.series_name_snapshot,
            provider=r.provider,
            model=r.model,
            operation=r.operation,
            operation_label=OPERATION_LABELS.get(r.operation, r.operation),
            cues_count=r.cues_count,
            prompt_tokens=r.prompt_tokens,
            cached_tokens=r.cached_tokens,
            completion_tokens=r.completion_tokens,
            reasoning_tokens=r.reasoning_tokens,
            total_tokens=r.total_tokens,
            cost_usd=round(r.cost_usd, 6),
            cost_eur=round(r.cost_eur, 6),
            cache_savings_usd=round(r.cache_savings_usd, 6),
            duration_ms=r.duration_ms,
            is_estimated=r.is_estimated,
            created_at=r.created_at,
        )
        for r in rows[:100]
    ]

    untracked = _count_untracked_legacy_projects(db)

    return AnalyticsOverviewResponse(
        period=period,
        usd_to_eur=USD_TO_EUR,
        summary=summary,
        daily=daily,
        by_model=by_model,
        by_operation=by_operation,
        by_series=by_series,
        by_project=by_project,
        recent_calls=recent_calls,
        available_models=all_models,
        untracked_legacy_projects=len(untracked),
        has_estimated_rows=has_estimated,
    )


@router.post("/backfill-legacy", response_model=BackfillLegacyResponse)
def backfill_legacy_usage_estimates(
    db: Session = Depends(get_db),
) -> BackfillLegacyResponse:
    """Create clearly-labeled estimated usage entries for projects translated before exact tracking existed."""
    untracked = _count_untracked_legacy_projects(db)
    openai_row = db.scalar(select(AIProvider).where(AIProvider.provider_name == "openai"))
    cfg = openai_row.configuration if openai_row and isinstance(openai_row.configuration, dict) else {}
    default_model = str(cfg.get("model") or "gpt-6-luna")

    count = 0
    total_usd = 0.0
    for proj in untracked:
        try:
            est = estimate_project_translation_cost(
                db,
                proj.id,
                provider_override="openai",
                model_override=default_model,
                mode="all",
                use_two_pass=bool(proj.translation_bible),
            )
        except Exception:
            continue

        translated_cues = db.scalar(
            select(func.count(SubtitleEntry.id)).where(
                SubtitleEntry.project_id == proj.id,
                func.length(func.trim(SubtitleEntry.translated_text)) > 0,
            )
        ) or 0
        if translated_cues <= 0:
            continue

        ratio = min(1.0, translated_cues / max(1, int(est["cues_to_translate"])))
        sel = est["selected"]
        p_tokens = int(round(int(sel["input_tokens"]) * ratio))
        c_tokens = int(round(int(sel["output_tokens"]) * ratio))
        cost_usd = round(float(sel["estimated_cost_usd"]) * ratio, 6)
        cost_eur = round(cost_usd * USD_TO_EUR, 6)

        series_name = None
        if proj.series_id is not None:
            s = db.get(Series, proj.series_id)
            if s is not None:
                series_name = s.name[:255]

        db.add(
            TokenUsageLog(
                project_id=proj.id,
                series_id=proj.series_id,
                project_name_snapshot=proj.name[:255],
                series_name_snapshot=series_name,
                provider="openai",
                model=str(sel["model"]),
                operation="historical_estimate",
                cues_count=int(translated_cues),
                prompt_tokens=p_tokens,
                cached_tokens=0,
                completion_tokens=c_tokens,
                reasoning_tokens=0,
                total_tokens=p_tokens + c_tokens,
                cost_usd=cost_usd,
                cost_eur=cost_eur,
                cache_savings_usd=0.0,
                duration_ms=0,
                is_estimated=True,
                created_at=proj.updated_at,
            )
        )
        count += 1
        total_usd += cost_usd

    db.commit()
    return BackfillLegacyResponse(
        backfilled_projects=count,
        estimated_total_usd=round(total_usd, 6),
        estimated_total_eur=round(total_usd * USD_TO_EUR, 6),
    )


@router.delete("/logs")
def clear_analytics_logs(
    only_estimated: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Delete either only historical estimates (default) or all token usage logs."""
    stmt = delete(TokenUsageLog)
    if only_estimated:
        stmt = stmt.where(TokenUsageLog.is_estimated.is_(True))
    res = db.execute(stmt)
    db.commit()
    return {"deleted": int(res.rowcount or 0)}


@router.get("/export-csv")
def export_analytics_csv(
    period: Literal["all", "7d", "30d", "90d"] = Query(default="all"),
    model: str | None = Query(default=None),
    include_estimated: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> Response:
    """Download complete token & cost ledger as UTF-8 BOM CSV for Excel/Sheets."""
    stmt = select(TokenUsageLog)
    cutoff = _period_cutoff(period)
    if cutoff is not None:
        stmt = stmt.where(TokenUsageLog.created_at >= cutoff)
    if model and model.strip() and model != "all":
        stmt = stmt.where(TokenUsageLog.model == model.strip())
    if not include_estimated:
        stmt = stmt.where(TokenUsageLog.is_estimated.is_(False))
    rows = list(db.scalars(stmt.order_by(TokenUsageLog.created_at.desc())).all())

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "date_utc",
            "projet",
            "serie",
            "modele",
            "operation",
            "source",
            "repliques",
            "prompt_tokens",
            "cached_tokens",
            "completion_tokens",
            "reasoning_tokens",
            "total_tokens",
            "cout_usd",
            "cout_eur",
            "economie_cache_usd",
            "latence_ms",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.created_at.isoformat(),
                r.project_name_snapshot,
                r.series_name_snapshot or "",
                r.model,
                OPERATION_LABELS.get(r.operation, r.operation),
                "estime" if r.is_estimated else "exact_api",
                r.cues_count,
                r.prompt_tokens,
                r.cached_tokens,
                r.completion_tokens,
                r.reasoning_tokens,
                r.total_tokens,
                f"{r.cost_usd:.6f}",
                f"{r.cost_eur:.6f}",
                f"{r.cache_savings_usd:.6f}",
                r.duration_ms,
            ]
        )

    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="subtitle_studio_analytics_tokens.csv"',
        },
    )
