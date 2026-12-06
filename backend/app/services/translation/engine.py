from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.settings import get_or_create_settings
from app.core.security import decrypt_secret
from app.models import (
    AIProvider,
    JobStatus,
    ProcessingJob,
    Project,
    ProjectSourceType,
    ProjectStatus,
    ReviewStatus,
    Series,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.providers import (
    PROVIDER_CATALOG,
    ProviderError,
    ProviderRateLimitError,
    ProviderResponseError,
    SubtitleCueInput,
    TranslatedCueResult,
    TranslationBatchRequest,
    TranslationProvider,
    build_translation_provider,
)
from app.providers.base import TokenUsageSnapshot
from app.providers.protocol import build_bible_prompts
from app.services.translation.usage_tracker import record_token_usage

logger = logging.getLogger(__name__)

CONTEXT_BEFORE_WINDOW = 8
CONTEXT_AFTER_WINDOW = 5


class TranslationSetupError(ValueError):
    """Raised when a translation cannot start due to missing provider config or cues."""


def resolve_configured_provider(
    db: Session,
    provider_name: str,
    *,
    require_active: bool = True,
    model_override: str | None = None,
) -> tuple[TranslationProvider, str]:
    """Load, decrypt, and instantiate the configured OpenAI GPT-6 provider from PostgreSQL."""
    # Automatically normalize any legacy project provider (gemini/anthropic) to openai
    effective_provider = provider_name if provider_name in PROVIDER_CATALOG else "openai"
    meta = PROVIDER_CATALOG[effective_provider]

    row = db.scalar(select(AIProvider).where(AIProvider.provider_name == effective_provider))
    if row is None or not row.encrypted_api_key:
        raise TranslationSetupError(
            f"Aucune clé API n'est configurée pour {meta.display_name}. "
            "Ajoutez une clé dans l'écran Moteurs IA."
        )
    if require_active and not row.active:
        raise TranslationSetupError(
            f"Le moteur {meta.display_name} est actuellement désactivé. "
            "Activez-le dans l'écran Moteurs IA."
        )

    try:
        api_key = decrypt_secret(row.encrypted_api_key)
    except ValueError as exc:
        raise TranslationSetupError(
            f"Impossible de déchiffrer la clé API de {meta.display_name}. Réenregistrez-la dans Moteurs IA."
        ) from exc

    config = dict(row.configuration or {})
    raw_stored_model = str(config.get("model") or meta.default_model).strip()
    stored_model = (
        raw_stored_model
        if raw_stored_model.lower().startswith("gpt-6")
        else meta.default_model
    )
    selected_model = (
        model_override.strip()
        if model_override and model_override.strip()
        else stored_model
    )
    temperature = float(config.get("temperature", 0.2))

    provider = build_translation_provider(
        provider_name=effective_provider,
        api_key=api_key,
        model=selected_model,
        temperature=temperature,
    )
    return provider, selected_model


def _is_non_verbal_symbol_cue(text: str) -> bool:
    """Return True for cues with no letters (e.g., '♪♪', '♪', '...', '—')."""
    stripped = text.strip()
    return bool(stripped) and not any(ch.isalpha() for ch in stripped)


def _sub_request(
    base_request: TranslationBatchRequest,
    items: list[SubtitleCueInput],
) -> TranslationBatchRequest:
    return TranslationBatchRequest(
        items=items,
        context_before=base_request.context_before,
        context_after=base_request.context_after,
        source_language=base_request.source_language,
        target_language=base_request.target_language,
        style=base_request.style,
        register=base_request.register,
        system_prompt=base_request.system_prompt,
        model=base_request.model,
        extra_params=dict(base_request.extra_params),
    )


def translate_batch_with_retries(
    provider: TranslationProvider,
    request: TranslationBatchRequest,
    *,
    max_attempts: int = 3,
    max_rate_limit_retries: int = 6,
    base_backoff_seconds: float = 1.5,
    _allow_split: bool = True,
    on_usage: Callable[[TokenUsageSnapshot, int], None] | None = None,
) -> list[TranslatedCueResult]:
    """Translate a batch with retries, Retry-After rate-limit backoff, partial recovery, and halving."""
    collected: dict[str, str] = {}
    remaining_items: list[SubtitleCueInput] = list(request.items)
    last_error: Exception | None = None
    attempt = 0
    rate_limit_hits = 0

    while attempt < max_attempts:
        current_request = (
            request
            if len(remaining_items) == len(request.items)
            else _sub_request(request, remaining_items)
        )
        try:
            try:
                batch_results = provider.translate(current_request)
            finally:
                usage = provider.pop_last_usage()
                if usage is not None and on_usage is not None:
                    on_usage(usage, len(current_request.items))
            for res in batch_results:
                collected[res.id] = res.translated_text
            remaining_items = [item for item in request.items if item.id not in collected]
            if not remaining_items:
                return [
                    TranslatedCueResult(id=item.id, translated_text=collected[item.id])
                    for item in request.items
                ]
            attempt += 1
        except ProviderRateLimitError as exc:
            last_error = exc
            rate_limit_hits += 1
            if rate_limit_hits > max_rate_limit_retries:
                raise
            if base_backoff_seconds <= 0:
                sleep_for = 0.0
            elif exc.retry_after_seconds is not None:
                sleep_for = min(65.0, max(2.0, exc.retry_after_seconds + 1.0))
            else:
                sleep_for = min(60.0, base_backoff_seconds * 4.0 * (2 ** (rate_limit_hits - 1)))
            logger.warning(
                "Rate limit on %s (hit %d/%d): %s — waiting %.1fs before retry",
                provider.provider_name,
                rate_limit_hits,
                max_rate_limit_retries,
                exc,
                sleep_for,
            )
            if sleep_for > 0:
                time.sleep(sleep_for)
        except ProviderResponseError as exc:
            last_error = exc
            attempt += 1
            if exc.partial_results:
                collected.update(exc.partial_results)
                # Preserve non-verbal musical/punctuation cues (e.g. '♪♪') if the model skipped them
                for item in request.items:
                    if item.id not in collected and _is_non_verbal_symbol_cue(item.text):
                        collected[item.id] = item.text.strip()

                remaining_items = [item for item in request.items if item.id not in collected]
                if not remaining_items:
                    logger.info(
                        "Recovered all %d cues on %s via partial results + symbol preservation.",
                        len(request.items),
                        provider.provider_name,
                    )
                    return [
                        TranslatedCueResult(id=item.id, translated_text=collected[item.id])
                        for item in request.items
                    ]

                logger.warning(
                    "Partial batch on %s (attempt %d/%d): saved %d/%d cues, retrying %d missing cue(s).",
                    provider.provider_name,
                    attempt,
                    max_attempts,
                    len(collected),
                    len(request.items),
                    len(remaining_items),
                )
            else:
                logger.warning(
                    "Invalid/empty response on %s (attempt %d/%d): %s",
                    provider.provider_name,
                    attempt,
                    max_attempts,
                    exc,
                )

            if attempt < max_attempts:
                sleep_for = base_backoff_seconds * (2 ** (attempt - 1))
                if sleep_for > 0:
                    time.sleep(sleep_for)
        except ProviderError as exc:
            last_error = exc
            attempt += 1
            if not exc.retryable or attempt >= max_attempts:
                raise
            sleep_for = base_backoff_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Retryable provider error on %s (attempt %d/%d): %s — retrying in %.1fs",
                provider.provider_name,
                attempt,
                max_attempts,
                exc,
                sleep_for,
            )
            if sleep_for > 0:
                time.sleep(sleep_for)

    # Fallback: if multiple items still remain after retries (e.g. truncated JSON or stubborn batch),
    # split remaining items in half recursively down to individual cues.
    if _allow_split and len(remaining_items) > 1 and isinstance(last_error, ProviderResponseError):
        mid = len(remaining_items) // 2
        logger.warning(
            "Splitting %d remaining cues into %d + %d sub-batches on %s.",
            len(remaining_items),
            mid,
            len(remaining_items) - mid,
            provider.provider_name,
        )
        left_res = translate_batch_with_retries(
            provider,
            _sub_request(request, remaining_items[:mid]),
            max_attempts=2,
            base_backoff_seconds=base_backoff_seconds,
            _allow_split=True,
            on_usage=on_usage,
        )
        right_res = translate_batch_with_retries(
            provider,
            _sub_request(request, remaining_items[mid:]),
            max_attempts=2,
            base_backoff_seconds=base_backoff_seconds,
            _allow_split=True,
            on_usage=on_usage,
        )
        for res in left_res + right_res:
            collected[res.id] = res.translated_text
        return [
            TranslatedCueResult(id=item.id, translated_text=collected[item.id])
            for item in request.items
        ]

    # Final guard for a single remaining non-verbal symbol cue
    for item in list(remaining_items):
        if _is_non_verbal_symbol_cue(item.text):
            collected[item.id] = item.text.strip()
    remaining_items = [item for item in request.items if item.id not in collected]
    if not remaining_items:
        return [
            TranslatedCueResult(id=item.id, translated_text=collected[item.id])
            for item in request.items
        ]

    assert last_error is not None
    raise last_error


def _build_context_window(
    all_entries: list[SubtitleEntry],
    batch_indices: list[int],
    before_window: int = CONTEXT_BEFORE_WINDOW,
    after_window: int = CONTEXT_AFTER_WINDOW,
) -> tuple[list[str], list[str]]:
    first_idx = min(batch_indices)
    last_idx = max(batch_indices)

    before_entries = all_entries[max(0, first_idx - before_window) : first_idx]
    after_entries = all_entries[last_idx + 1 : last_idx + 1 + after_window]

    context_before: list[str] = []
    for entry in before_entries:
        if entry.translated_text.strip():
            context_before.append(f"{entry.original_text} => {entry.translated_text}")
        elif entry.original_text.strip():
            context_before.append(entry.original_text)

    context_after = [
        entry.original_text for entry in after_entries if entry.original_text.strip()
    ]
    return context_before, context_after


def _evaluate_review_status(
    entry: SubtitleEntry,
    translated_text: str,
    max_chars_per_line: int,
) -> ReviewStatus:
    """Flag lines that look untranslated or violate subtitle readability thresholds."""
    cleaned = translated_text.strip()
    orig = entry.original_text.strip()
    if not cleaned:
        return ReviewStatus.NEEDS_REVIEW

    # Suspiciously identical to source on longer dialogue lines
    if len(orig) >= 24 and cleaned.lower() == orig.lower():
        return ReviewStatus.NEEDS_REVIEW

    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    max_len = max((len(line) for line in lines), default=0)
    if max_len > max_chars_per_line + 14:
        return ReviewStatus.NEEDS_REVIEW

    duration_s = max(0.0, (entry.end_time - entry.start_time) / 1000.0)
    if duration_s >= 0.8:
        total_chars = sum(len(line) for line in lines)
        if (total_chars / duration_s) > 25.0:
            return ReviewStatus.NEEDS_REVIEW

    return ReviewStatus.DRAFT


def _get_effective_bible(db: Session, project: Project) -> str:
    """Resolve shared Series Bible first, falling back to episode-level Bible."""
    if project.series_id is not None:
        series = db.get(Series, project.series_id)
        if series is not None and (series.translation_bible or "").strip():
            return series.translation_bible.strip()
    return (project.translation_bible or "").strip()


def generate_series_translation_bible(
    db: Session,
    series_id: uuid.UUID,
    *,
    model_override: str | None = None,
    episode_id: uuid.UUID | None = None,
    provider_instance: TranslationProvider | None = None,
) -> str:
    """Generate a shared Translation Bible for an entire Series from its episodes' scripts."""
    series = db.get(Series, series_id)
    if series is None:
        raise TranslationSetupError("Série / dossier introuvable.")

    episodes = list(
        db.scalars(
            select(Project)
            .where(Project.series_id == series_id)
            .order_by(Project.episode_number.asc().nulls_last(), Project.created_at.asc())
        ).all()
    )
    if episode_id is not None:
        episodes = [e for e in episodes if e.id == episode_id] or episodes

    script_lines: list[str] = []
    for ep in episodes[:3]:
        ep_entries = list(
            db.scalars(
                select(SubtitleEntry)
                .where(SubtitleEntry.project_id == ep.id)
                .order_by(SubtitleEntry.sequence_number.asc())
            ).all()
        )
        lines = [e.original_text.strip() for e in ep_entries if e.original_text.strip()]
        if lines:
            script_lines.append(f"=== {ep.name} ===")
            script_lines.extend(lines)
        if sum(len(l) for l in script_lines) > 75_000:
            break

    if not script_lines:
        raise TranslationSetupError("Aucun épisode de cette série ne contient de sous-titres à analyser.")

    if provider_instance is not None:
        provider = provider_instance
        selected_model = model_override
    else:
        provider, selected_model = resolve_configured_provider(
            db, "openai", model_override=model_override
        )

    sys_prompt, user_prompt = build_bible_prompts(
        project_name=series.name,
        script_lines=script_lines,
        source_language=series.source_language,
        target_language=series.target_language,
        style=series.translation_style.value,
        register=series.translation_register.value,
    )
    bible_text = provider.generate_text(
        system_prompt=sys_prompt,
        user_prompt=user_prompt,
        model=selected_model,
    ).strip()
    record_token_usage(
        db,
        usage=provider.pop_last_usage(),
        provider=provider.provider_name,
        fallback_model=selected_model or "gpt-6-luna",
        operation="series_bible",
        cues_count=len(script_lines),
        series=series,
    )

    if bible_text:
        series.translation_bible = bible_text[:12000]
        series.updated_at = utcnow()
    db.commit()
    db.refresh(series)

    return series.translation_bible


def generate_project_translation_bible(
    db: Session,
    project_id: uuid.UUID,
    *,
    provider_override: str | None = None,
    model_override: str | None = None,
    provider_instance: TranslationProvider | None = None,
) -> str:
    """Pass 1: Read the full script once to build characters, tu/vous rules, tone, and glossary."""
    project = db.get(Project, project_id)
    if project is None:
        raise TranslationSetupError("Projet introuvable.")

    entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    script_lines = [e.original_text.strip() for e in entries if e.original_text.strip()]
    if not script_lines:
        raise TranslationSetupError("Ce projet ne contient aucun sous-titre à analyser.")

    provider_name = provider_override or project.ai_provider
    if provider_instance is not None:
        provider = provider_instance
        selected_model = model_override
    else:
        provider, selected_model = resolve_configured_provider(
            db, provider_name, model_override=model_override
        )

    sys_prompt, user_prompt = build_bible_prompts(
        project_name=project.name,
        script_lines=script_lines,
        source_language=project.source_language,
        target_language=project.target_language,
        style=project.translation_style.value,
        register=project.translation_register.value,
    )

    bible_text = provider.generate_text(
        system_prompt=sys_prompt,
        user_prompt=user_prompt,
        model=selected_model,
    ).strip()
    record_token_usage(
        db,
        usage=provider.pop_last_usage(),
        provider=provider.provider_name,
        fallback_model=selected_model or "gpt-6-luna",
        operation="bible_pass",
        cues_count=len(script_lines),
        project=project,
    )

    if bible_text:
        trimmed = bible_text[:12000]
        project.translation_bible = trimmed
        project.updated_at = utcnow()
        if project.series_id is not None:
            series = db.get(Series, project.series_id)
            if series is not None:
                series.translation_bible = trimmed
                series.updated_at = utcnow()
    db.commit()
    db.refresh(project)

    return project.translation_bible


def run_project_translation_job(
    db: Session,
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    mode: str = "resume",
    provider_override: str | None = None,
    model_override: str | None = None,
    use_two_pass: bool = True,
    entry_ids: list[uuid.UUID] | None = None,
    provider_instance: TranslationProvider | None = None,
    inter_batch_delay: float = 0.25,
    base_backoff_seconds: float = 1.5,
) -> ProcessingJob:
    """Execute 2-pass contextual batch translation, committing after every batch."""
    project = db.get(Project, project_id)
    job = db.get(ProcessingJob, job_id)
    if project is None or job is None:
        raise TranslationSetupError("Projet ou tâche de traduction introuvable.")

    studio_settings = get_or_create_settings(db)
    provider_name = provider_override or project.ai_provider

    job.status = JobStatus.RUNNING
    job.progress = 2
    job.error_message = None
    project.status = ProjectStatus.PROCESSING
    project.updated_at = utcnow()
    db.commit()

    try:
        if provider_instance is not None:
            provider = provider_instance
            selected_model = model_override
        else:
            provider, selected_model = resolve_configured_provider(
                db, provider_name, model_override=model_override
            )

        all_entries = list(
            db.scalars(
                select(SubtitleEntry)
                .where(SubtitleEntry.project_id == project_id)
                .order_by(SubtitleEntry.sequence_number.asc())
            ).all()
        )
        if not all_entries:
            raise TranslationSetupError("Ce projet ne contient aucun sous-titre à traduire.")

        # PASS 1: Generate global Translation Bible if enabled & not yet present (series-aware!)
        existing_bible = _get_effective_bible(db, project)
        if use_two_pass and not existing_bible:
            script_lines = [e.original_text.strip() for e in all_entries if e.original_text.strip()]
            if len(script_lines) >= 15:
                try:
                    sys_p, usr_p = build_bible_prompts(
                        project_name=project.name,
                        script_lines=script_lines,
                        source_language=project.source_language,
                        target_language=project.target_language,
                        style=project.translation_style.value,
                        register=project.translation_register.value,
                    )
                    bible_text = provider.generate_text(
                        system_prompt=sys_p,
                        user_prompt=usr_p,
                        model=selected_model,
                    ).strip()
                    record_token_usage(
                        db,
                        usage=provider.pop_last_usage(),
                        provider=provider.provider_name,
                        fallback_model=selected_model or "gpt-6-luna",
                        operation="bible_pass",
                        cues_count=len(script_lines),
                        project=project,
                        job_id=job.id,
                    )
                    if bible_text:
                        trimmed = bible_text[:12000]
                        project.translation_bible = trimmed
                        if project.series_id is not None:
                            series = db.get(Series, project.series_id)
                            if series is not None and not (series.translation_bible or "").strip():
                                series.translation_bible = trimmed
                                series.updated_at = utcnow()
                        job.progress = 8
                        db.commit()
                        existing_bible = trimmed
                except NotImplementedError:
                    pass
                except Exception as exc:
                    # Non-fatal: log and continue batch translation cleanly
                    logger.warning("Pass 1 Translation Bible generation skipped: %s", exc)

        index_by_id = {entry.id: idx for idx, entry in enumerate(all_entries)}
        entry_id_filter = set(entry_ids) if entry_ids else None

        targets: list[SubtitleEntry] = []
        for entry in all_entries:
            if not entry.original_text.strip():
                continue
            if entry_id_filter is not None:
                if entry.id in entry_id_filter:
                    targets.append(entry)
            elif mode == "all":
                targets.append(entry)
            else:
                if not entry.translated_text.strip():
                    targets.append(entry)

        if not targets:
            job.status = JobStatus.COMPLETED
            job.progress = 100
            project.status = ProjectStatus.COMPLETED
            project.updated_at = utcnow()
            db.commit()
            db.refresh(job)
            return job

        batch_size = max(1, int(studio_settings.batch_size or 20))
        total_targets = len(targets)
        processed = 0
        bible_snapshot = existing_bible or _get_effective_bible(db, project)

        for batch_start in range(0, total_targets, batch_size):
            batch_entries = targets[batch_start : batch_start + batch_size]
            batch_indices = [index_by_id[e.id] for e in batch_entries]
            context_before, context_after = _build_context_window(
                all_entries, batch_indices
            )

            # Use short sequential IDs (e.g. "1", "2") instead of 36-char UUIDs so LLMs never typo IDs
            batch_request = TranslationBatchRequest(
                items=[
                    SubtitleCueInput(
                        id=str(e.sequence_number),
                        sequence_number=e.sequence_number,
                        text=e.original_text,
                    )
                    for e in batch_entries
                ],
                context_before=context_before,
                context_after=context_after,
                source_language=project.source_language,
                target_language=project.target_language,
                style=project.translation_style.value,
                register=project.translation_register.value,
                system_prompt=studio_settings.system_prompt,
                model=selected_model,
                extra_params={
                    "max_chars_per_line": studio_settings.max_chars_per_line,
                    "translation_bible": bible_snapshot,
                },
            )

            def _record_batch_usage(snap: TokenUsageSnapshot, count: int) -> None:
                record_token_usage(
                    db,
                    usage=snap,
                    provider=provider.provider_name,
                    fallback_model=selected_model or "gpt-6-luna",
                    operation="batch_translation",
                    cues_count=count,
                    project=project,
                    job_id=job.id,
                )

            results = translate_batch_with_retries(
                provider,
                batch_request,
                max_attempts=3,
                base_backoff_seconds=base_backoff_seconds,
                on_usage=_record_batch_usage,
            )
            result_map = {item.id: item.translated_text for item in results}

            for entry in batch_entries:
                translated_text = result_map[str(entry.sequence_number)].strip()
                entry.translated_text = translated_text
                entry.review_status = _evaluate_review_status(
                    entry,
                    translated_text,
                    studio_settings.max_chars_per_line,
                )

            processed += len(batch_entries)
            job.progress = min(99, max(10, int(8 + (processed / total_targets) * 91)))
            project.updated_at = utcnow()
            db.commit()

            if processed < total_targets and inter_batch_delay > 0:
                time.sleep(inter_batch_delay)

        all_translated = all(
            (not e.original_text.strip()) or bool(e.translated_text.strip())
            for e in all_entries
        )
        job.status = JobStatus.COMPLETED
        job.progress = 100
        job.error_message = None
        project.status = ProjectStatus.COMPLETED if all_translated else ProjectStatus.PENDING
        project.updated_at = utcnow()
        db.commit()
        db.refresh(job)

        # Bonus: pre-warm browser playback cache (AC3/MKV -> AAC) in the background so "Regarder" is instant
        if project.source_type == ProjectSourceType.VIDEO:
            try:
                from app.services.subtitle.storage import (
                    resolve_project_playback_cache_dir,
                    resolve_project_video_path,
                )
                from app.services.video import schedule_playback_prewarm

                video_path = resolve_project_video_path(project)
                schedule_playback_prewarm(
                    video_path,
                    cache_dir=resolve_project_playback_cache_dir(project.id),
                    delay_seconds=0.0,
                )
            except Exception:
                pass

        return job

    except Exception as exc:
        logger.exception("Translation job %s failed for project %s", job_id, project_id)
        db.rollback()
        failed_job = db.get(ProcessingJob, job_id)
        failed_project = db.get(Project, project_id)
        if failed_job is not None:
            failed_job.status = JobStatus.FAILED
            failed_job.error_message = str(exc)[:1000]
        if failed_project is not None:
            failed_project.status = ProjectStatus.ERROR
            failed_project.updated_at = utcnow()
        db.commit()
        if failed_job is not None:
            db.refresh(failed_job)
            return failed_job
        raise


def retranslate_single_entry(
    db: Session,
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    *,
    provider_override: str | None = None,
    model_override: str | None = None,
    provider_instance: TranslationProvider | None = None,
) -> SubtitleEntry:
    """Retranslate a single subtitle entry immediately with surrounding dialogue + Translation Bible."""
    project = db.get(Project, project_id)
    if project is None:
        raise TranslationSetupError("Projet introuvable.")

    all_entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    target_idx = next((i for i, e in enumerate(all_entries) if e.id == entry_id), None)
    if target_idx is None:
        raise TranslationSetupError("Sous-titre introuvable dans ce projet.")

    target = all_entries[target_idx]
    if not target.original_text.strip():
        raise TranslationSetupError("Impossible de retraduire un sous-titre source vide.")

    studio_settings = get_or_create_settings(db)
    provider_name = provider_override or project.ai_provider

    if provider_instance is not None:
        provider = provider_instance
        selected_model = model_override
    else:
        provider, selected_model = resolve_configured_provider(
            db, provider_name, model_override=model_override
        )

    context_before, context_after = _build_context_window(all_entries, [target_idx])
    batch_request = TranslationBatchRequest(
        items=[
            SubtitleCueInput(
                id=str(target.sequence_number),
                sequence_number=target.sequence_number,
                text=target.original_text,
            )
        ],
        context_before=context_before,
        context_after=context_after,
        source_language=project.source_language,
        target_language=project.target_language,
        style=project.translation_style.value,
        register=project.translation_register.value,
        system_prompt=studio_settings.system_prompt,
        model=selected_model,
        extra_params={
            "max_chars_per_line": studio_settings.max_chars_per_line,
            "translation_bible": _get_effective_bible(db, project),
        },
    )

    def _record_single_usage(snap: TokenUsageSnapshot, count: int) -> None:
        record_token_usage(
            db,
            usage=snap,
            provider=provider.provider_name,
            fallback_model=selected_model or "gpt-6-luna",
            operation="single_retranslate",
            cues_count=count,
            project=project,
        )

    results = translate_batch_with_retries(
        provider,
        batch_request,
        max_attempts=2,
        on_usage=_record_single_usage,
    )
    translated = results[0].translated_text.strip()
    target.translated_text = translated
    target.review_status = _evaluate_review_status(
        target, translated, studio_settings.max_chars_per_line
    )
    project.updated_at = utcnow()
    db.commit()
    db.refresh(target)
    return target
