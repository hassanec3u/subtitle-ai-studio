from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.settings import get_or_create_settings
from app.models import AIProvider, Project, Series, SubtitleEntry
from app.providers import PROVIDER_CATALOG
from app.services.translation.engine import (
    CONTEXT_AFTER_WINDOW,
    CONTEXT_BEFORE_WINDOW,
    TranslationSetupError,
)

USD_TO_EUR = 0.92


@dataclass(frozen=True)
class ModelPricingInfo:
    input_per_1m: float
    output_per_1m: float
    cached_input_per_1m: float | None
    tier: str  # "eco" | "balanced" | "cinema" | "premium"
    reasoning_multiplier: float = 1.0  # extra billed output tokens for reasoning models
    sec_per_batch: float = 3.0
    notes: str = ""
    pricing_known: bool = True


# Exact & prefix pricing table (USD per 1M tokens, standard pay-as-you-go rates)
_EXACT_PRICING: dict[str, ModelPricingInfo] = {
    # OpenAI GPT-6 family
    "gpt-6-luna": ModelPricingInfo(0.10, 0.50, 0.01, "eco", 1.25, 2.2, "Ultra économique, idéal pour séries entières"),
    "gpt-6.2-luna": ModelPricingInfo(0.10, 0.50, 0.01, "eco", 1.25, 2.2, "Ultra économique, idéal pour séries entières"),
    "gpt-6.1-terra": ModelPricingInfo(1.00, 5.00, 0.05, "cinema", 1.25, 2.8, "Écriture naturelle et dialogues fluides"),
    "gpt-6-sol": ModelPricingInfo(2.00, 10.00, 0.10, "cinema", 1.30, 3.2, "Haute fidélité et argot complexe"),
    "gpt-6.1-sol": ModelPricingInfo(2.00, 10.00, 0.10, "cinema", 1.30, 3.2, "Haute fidélité et argot complexe"),
    "gpt-6.2-sol": ModelPricingInfo(2.00, 10.00, 0.10, "cinema", 1.30, 3.2, "Référence pro nuances & cohérence"),
    "gpt-6-astra": ModelPricingInfo(9.00, 45.00, 0.90, "premium", 1.40, 4.5, "Modèle phare lourd (surdimensionné en sous-titres)"),
    "gpt-6.2-astra": ModelPricingInfo(9.00, 45.00, 0.90, "premium", 1.40, 4.5, "Modèle phare lourd (surdimensionné en sous-titres)"),
    # OpenAI GPT-5.x family
    "gpt-5.6-luna": ModelPricingInfo(0.15, 0.60, 0.015, "eco", 1.25, 2.4, "Très économique"),
    "gpt-5.6-terra": ModelPricingInfo(1.00, 5.00, 0.10, "cinema", 1.25, 2.9, "Bon équilibre écriture / prix"),
    "gpt-5.6-sol": ModelPricingInfo(2.00, 10.00, 0.20, "cinema", 1.30, 3.3, "Haute qualité"),
    "gpt-5-nano": ModelPricingInfo(0.05, 0.40, 0.005, "eco", 1.20, 2.0, "Coût minimal"),
    "gpt-5.4-nano": ModelPricingInfo(0.05, 0.40, 0.005, "eco", 1.20, 2.0, "Coût minimal"),
    "gpt-5-mini": ModelPricingInfo(0.25, 2.00, 0.025, "balanced", 1.25, 2.5, "Rapide et économique"),
    "gpt-5.4-mini": ModelPricingInfo(0.75, 4.50, 0.075, "balanced", 1.25, 2.6, "Solide polyvalent"),
    "gpt-5": ModelPricingInfo(1.25, 10.00, 0.125, "cinema", 1.30, 3.4, "Très bonne finesse stylistique"),
    "gpt-5.1": ModelPricingInfo(1.25, 10.00, 0.125, "cinema", 1.30, 3.4, "Très bonne finesse stylistique"),
    "gpt-5.2": ModelPricingInfo(1.75, 14.00, 0.175, "cinema", 1.30, 3.5, "Très bonne finesse stylistique"),
    "gpt-5.4": ModelPricingInfo(2.00, 12.00, 0.20, "cinema", 1.30, 3.5, "Très bonne finesse stylistique"),
    "gpt-5.5": ModelPricingInfo(2.00, 12.00, 0.20, "cinema", 1.30, 3.5, "Très bonne finesse stylistique"),
    # OpenAI GPT-4.1 & GPT-4o & o-series
    "gpt-4.1-nano": ModelPricingInfo(0.10, 0.40, 0.025, "eco", 1.0, 2.0, "Ultra rapide et léger"),
    "gpt-4.1-mini": ModelPricingInfo(0.40, 1.60, 0.10, "balanced", 1.0, 2.4, "Fiable, rapide et bon marché"),
    "gpt-4.1": ModelPricingInfo(2.00, 8.00, 0.50, "cinema", 1.0, 3.0, "Très stable en JSON et fidèle"),
    "gpt-4o-mini": ModelPricingInfo(0.15, 0.60, 0.075, "eco", 1.0, 2.3, "Ancienne génération économique"),
    "gpt-4o": ModelPricingInfo(2.50, 10.00, 1.25, "cinema", 1.0, 3.0, "Ancienne génération polyvalente"),
    "o4-mini": ModelPricingInfo(1.10, 4.40, 0.275, "balanced", 1.80, 4.2, "Raisonnement (moins adapté aux dialogues)"),
    "o3-mini": ModelPricingInfo(1.10, 4.40, 0.55, "balanced", 1.80, 4.2, "Raisonnement (moins adapté aux dialogues)"),
    "o3": ModelPricingInfo(2.00, 8.00, 0.50, "premium", 2.00, 5.0, "Raisonnement lourd (déconseillé sous-titres)"),
    # Google Gemini
    "gemini-2.5-flash-lite": ModelPricingInfo(0.10, 0.40, 0.025, "eco", 1.0, 1.8, "Très rapide et quasi gratuit"),
    "gemini-2.0-flash": ModelPricingInfo(0.10, 0.40, 0.025, "eco", 1.0, 1.8, "Rapide et économique"),
    "gemini-2.5-flash": ModelPricingInfo(0.30, 2.50, 0.075, "balanced", 1.10, 2.2, "Excellent Q/P et gros contexte"),
    "gemini-2.5-pro": ModelPricingInfo(1.25, 10.00, 0.31, "cinema", 1.20, 3.2, "Grand contexte, très cohérent"),
    # Anthropic Claude
    "claude-3-5-haiku-20241022": ModelPricingInfo(0.80, 4.00, 0.08, "balanced", 1.0, 2.2, "Rapide et naturel en français"),
    "claude-3-5-sonnet-20241022": ModelPricingInfo(3.00, 15.00, 0.30, "cinema", 1.0, 3.0, "Très naturel en français"),
    "claude-3-7-sonnet-20250219": ModelPricingInfo(3.00, 15.00, 0.30, "cinema", 1.0, 3.1, "Excellente fluidité cinéma"),
    "claude-sonnet-4-20250514": ModelPricingInfo(3.00, 15.00, 0.30, "cinema", 1.0, 3.1, "Référence style & argot français"),
    "claude-opus-4-20250514": ModelPricingInfo(15.00, 75.00, 1.50, "premium", 1.0, 4.2, "Ultra premium (très cher)"),
}

# Curated comparison roster shown in the analytics comparator (OpenAI GPT-6 lineup)
_COMPARISON_ROSTER: tuple[tuple[str, str], ...] = (
    ("openai", "gpt-6-luna"),
    ("openai", "gpt-6.2-luna"),
    ("openai", "gpt-6.1-terra"),
    ("openai", "gpt-6-sol"),
    ("openai", "gpt-6.1-sol"),
    ("openai", "gpt-6.2-sol"),
    ("openai", "gpt-6-astra"),
    ("openai", "gpt-6.2-astra"),
)


def resolve_model_pricing(provider_name: str, model: str) -> ModelPricingInfo:
    """Resolve exact or family-matched pricing for any model ID (including dated snapshots)."""
    key = model.strip().lower()
    if key in _EXACT_PRICING:
        return _EXACT_PRICING[key]

    # Longest prefix match (handles snapshots like gpt-4.1-2025-04-14, gpt-5.4-mini-2026-03-17)
    for prefix in sorted(_EXACT_PRICING.keys(), key=len, reverse=True):
        if key.startswith(prefix + "-") or key.startswith(prefix + "."):
            return _EXACT_PRICING[prefix]

    # Family heuristics for newer releases (e.g., Claude 5.5, Gemini 3.8/4, GPT-6 variants)
    if "luna" in key:
        return ModelPricingInfo(0.10, 0.50, 0.01, "eco", 1.25, 2.2, "Famille Luna (estimation)")
    if "terra" in key:
        return ModelPricingInfo(1.00, 5.00, 0.05, "cinema", 1.25, 2.8, "Famille Terra (estimation)")
    if "sol" in key:
        return ModelPricingInfo(2.00, 10.00, 0.10, "cinema", 1.30, 3.2, "Famille Sol (estimation)")
    if "astra" in key:
        return ModelPricingInfo(9.00, 45.00, 0.90, "premium", 1.40, 4.5, "Famille Astra (estimation)")
    if "nano" in key:
        return ModelPricingInfo(0.08, 0.40, 0.01, "eco", 1.1, 2.0, "Modèle Nano (estimation)")
    if "mini" in key:
        return ModelPricingInfo(0.45, 2.20, 0.05, "balanced", 1.15, 2.5, "Modèle Mini (estimation)")
    if "pro" in key and provider_name == "openai":
        return ModelPricingInfo(15.00, 60.00, 1.50, "premium", 1.50, 5.0, "Modèle Pro lourd (estimation)")
    if "haiku" in key:
        return ModelPricingInfo(0.25, 1.25, 0.03, "eco", 1.0, 2.1, "Famille Haiku (estimation)")
    if "sonnet" in key:
        return ModelPricingInfo(2.50, 12.50, 0.25, "cinema", 1.0, 3.1, "Famille Sonnet (estimation)")
    if "opus" in key:
        return ModelPricingInfo(6.00, 30.00, 0.60, "premium", 1.0, 4.2, "Famille Opus (estimation)")
    if "flash-lite" in key:
        return ModelPricingInfo(0.15, 0.60, 0.03, "eco", 1.0, 1.9, "Famille Flash-Lite (estimation)")
    if "flash" in key:
        return ModelPricingInfo(0.50, 3.00, 0.10, "balanced", 1.1, 2.2, "Famille Flash (estimation)")
    if "gemini" in key and "pro" in key:
        return ModelPricingInfo(1.75, 11.00, 0.35, "cinema", 1.2, 3.2, "Famille Gemini Pro (estimation)")

    # Conservative fallback for unknown custom model IDs
    return ModelPricingInfo(
        input_per_1m=1.50,
        output_per_1m=6.00,
        cached_input_per_1m=None,
        tier="balanced",
        reasoning_multiplier=1.0,
        sec_per_batch=3.0,
        notes="Tarif estimé (modèle personnalisé)",
        pricing_known=False,
    )


def _approx_tokens(char_count: int) -> int:
    # English/French mixed dialogue averages ~3.7 chars per token
    return max(1, int(math.ceil(char_count / 3.7))) if char_count > 0 else 0


def _compute_cost_for_model(
    *,
    provider_name: str,
    model: str,
    pass1_input_tokens: int,
    pass1_output_tokens: int,
    pass2_static_input_tokens: int,
    pass2_dynamic_input_tokens: int,
    pass2_base_output_tokens: int,
    batch_count: int,
    is_selected: bool,
    provider_active: bool,
) -> dict:
    pricing = resolve_model_pricing(provider_name, model)
    provider_meta = PROVIDER_CATALOG.get(provider_name)
    provider_label = provider_meta.display_name if provider_meta else provider_name

    # Total input & output tokens (applying light reasoning overhead on GPT-5/6/o-series)
    total_input_tokens = pass1_input_tokens + pass2_static_input_tokens + pass2_dynamic_input_tokens
    total_output_tokens = int(
        round((pass1_output_tokens + pass2_base_output_tokens) * pricing.reasoning_multiplier)
    )

    # Standard (worst-case uncached) cost
    standard_input_usd = (total_input_tokens / 1_000_000.0) * pricing.input_per_1m
    output_usd = (total_output_tokens / 1_000_000.0) * pricing.output_per_1m
    estimated_cost_usd = round(standard_input_usd + output_usd, 4)

    # With automatic prompt caching on repeated system prompt + Bible (~85% cache hit across batches 2..N)
    if pricing.cached_input_per_1m is not None and batch_count > 1 and pass2_static_input_tokens > 0:
        first_batch_static = pass2_static_input_tokens / batch_count
        cached_portion = max(0.0, pass2_static_input_tokens - first_batch_static)
        uncached_portion = total_input_tokens - cached_portion
        cached_input_usd = (
            (uncached_portion / 1_000_000.0) * pricing.input_per_1m
            + (cached_portion / 1_000_000.0) * pricing.cached_input_per_1m
        )
        estimated_cost_cached_usd = round(cached_input_usd + output_usd, 4)
    else:
        estimated_cost_cached_usd = estimated_cost_usd

    estimated_duration_seconds = int(
        round((8 if pass1_input_tokens > 0 else 0) + batch_count * pricing.sec_per_batch)
    )

    return {
        "provider_name": provider_name,
        "provider_label": provider_label,
        "model": model,
        "tier": pricing.tier,
        "notes": pricing.notes,
        "pricing_known": pricing.pricing_known,
        "provider_active": provider_active,
        "is_selected": is_selected,
        "input_price_per_1m": pricing.input_per_1m,
        "output_price_per_1m": pricing.output_per_1m,
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "estimated_cost_usd": estimated_cost_usd,
        "estimated_cost_eur": round(estimated_cost_usd * USD_TO_EUR, 4),
        "estimated_cost_cached_usd": estimated_cost_cached_usd,
        "estimated_cost_cached_eur": round(estimated_cost_cached_usd * USD_TO_EUR, 4),
        "estimated_duration_seconds": estimated_duration_seconds,
    }


def estimate_project_translation_cost(
    db: Session,
    project_id: uuid.UUID,
    *,
    provider_override: str | None = None,
    model_override: str | None = None,
    mode: str = "resume",
    use_two_pass: bool = True,
) -> dict:
    """Estimate token usage, duration, and USD/EUR cost for translating a project across models."""
    project = db.get(Project, project_id)
    if project is None:
        raise TranslationSetupError("Projet introuvable.")

    studio_settings = get_or_create_settings(db)
    entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )

    provider_rows = {
        row.provider_name: row for row in db.scalars(select(AIProvider)).all()
    }
    active_providers = {
        name for name, row in provider_rows.items() if row.active and row.encrypted_api_key
    }

    target_provider = "openai"
    meta = PROVIDER_CATALOG["openai"]
    row = provider_rows.get(target_provider)
    raw_configured = str((row.configuration or {}).get("model") or meta.default_model).strip() if row else meta.default_model
    configured_model = raw_configured if raw_configured.lower().startswith("gpt-6") else meta.default_model
    target_model = (model_override.strip() if model_override and model_override.strip() else configured_model)

    total_cues = len(entries)
    non_empty = [e for e in entries if e.original_text.strip()]
    translated_cues = sum(1 for e in non_empty if e.translated_text.strip())
    if mode == "all":
        targets = non_empty
    else:
        targets = [e for e in non_empty if not e.translated_text.strip()]

    cues_to_translate = len(targets)
    batch_size = max(1, int(studio_settings.batch_size or 20))
    batch_count = math.ceil(cues_to_translate / batch_size) if cues_to_translate > 0 else 0

    total_source_chars = sum(len(e.original_text.strip()) for e in targets)
    all_script_chars = sum(len(e.original_text.strip()) for e in non_empty)
    avg_cue_chars = (all_script_chars / len(non_empty)) if non_empty else 32.0

    # Pass 1 (Bible): only billed when use_two_pass=True, >=15 cues, and neither episode nor parent Series has a bible
    series_bible = ""
    if project.series_id is not None:
        parent_series = db.get(Series, project.series_id)
        if parent_series is not None:
            series_bible = (parent_series.translation_bible or "").strip()
    effective_bible_text = series_bible or (project.translation_bible or "").strip()
    has_existing_bible = bool(effective_bible_text)
    needs_pass1 = bool(use_two_pass and not has_existing_bible and len(non_empty) >= 15 and cues_to_translate > 0)
    if needs_pass1:
        # build_bible_prompts caps script at 90,000 chars + ~1,000 chars instructions
        pass1_input_tokens = _approx_tokens(min(90_000, all_script_chars) + 1_100)
        pass1_output_tokens = 950  # ~450 words French Bible
    else:
        pass1_input_tokens = 0
        pass1_output_tokens = 0

    # Pass 2 (Batches): static prefix (system prompt + bible) vs dynamic payload (context + cues JSON)
    bible_chars = len(effective_bible_text) if has_existing_bible else (3_000 if use_two_pass and len(non_empty) >= 15 else 0)
    static_prompt_chars = len((studio_settings.system_prompt or "").strip()) + 950 + bible_chars
    static_tokens_per_batch = _approx_tokens(static_prompt_chars)
    pass2_static_input_tokens = static_tokens_per_batch * batch_count

    # Context before (8 cues * ~2x for orig => fr) + context after (5 cues) + JSON framing (~16 tokens/cue)
    context_chars_per_batch = int(
        (CONTEXT_BEFORE_WINDOW * avg_cue_chars * 2.1) + (CONTEXT_AFTER_WINDOW * avg_cue_chars)
    )
    pass2_dynamic_input_tokens = (
        _approx_tokens(total_source_chars)
        + (_approx_tokens(context_chars_per_batch) * batch_count)
        + (cues_to_translate * 16)
    )

    # French translation expands text ~1.18x + ~12 JSON wrapper tokens per cue
    pass2_base_output_tokens = int(round(_approx_tokens(total_source_chars) * 1.18)) + (
        cues_to_translate * 12
    )

    selected_estimate = _compute_cost_for_model(
        provider_name=target_provider,
        model=target_model,
        pass1_input_tokens=pass1_input_tokens,
        pass1_output_tokens=pass1_output_tokens,
        pass2_static_input_tokens=pass2_static_input_tokens,
        pass2_dynamic_input_tokens=pass2_dynamic_input_tokens,
        pass2_base_output_tokens=pass2_base_output_tokens,
        batch_count=batch_count,
        is_selected=True,
        provider_active=target_provider in active_providers,
    )

    # Build deduplicated multi-model comparison list (always including the selected model)
    seen_pairs: set[tuple[str, str]] = {(target_provider, target_model)}
    comparisons: list[dict] = [selected_estimate]
    for p_name, m_name in _COMPARISON_ROSTER:
        if (p_name, m_name) in seen_pairs:
            continue
        seen_pairs.add((p_name, m_name))
        comparisons.append(
            _compute_cost_for_model(
                provider_name=p_name,
                model=m_name,
                pass1_input_tokens=pass1_input_tokens,
                pass1_output_tokens=pass1_output_tokens,
                pass2_static_input_tokens=pass2_static_input_tokens,
                pass2_dynamic_input_tokens=pass2_dynamic_input_tokens,
                pass2_base_output_tokens=pass2_base_output_tokens,
                batch_count=batch_count,
                is_selected=False,
                provider_active=p_name in active_providers,
            )
        )

    comparisons.sort(key=lambda item: (item["estimated_cost_usd"], item["model"]))

    return {
        "project_id": project.id,
        "project_name": project.name,
        "mode": mode,
        "use_two_pass": use_two_pass,
        "has_existing_bible": has_existing_bible,
        "includes_pass1_bible": needs_pass1,
        "total_cues": total_cues,
        "translated_cues": translated_cues,
        "cues_to_translate": cues_to_translate,
        "batch_size": batch_size,
        "batch_count": batch_count,
        "total_source_chars": total_source_chars,
        "pass1_input_tokens": pass1_input_tokens,
        "pass1_output_tokens": pass1_output_tokens,
        "pass2_input_tokens": pass2_static_input_tokens + pass2_dynamic_input_tokens,
        "pass2_output_tokens": pass2_base_output_tokens,
        "selected": selected_estimate,
        "comparisons": comparisons,
    }
