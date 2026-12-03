from __future__ import annotations

import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import JobStatus, JobType, ProcessingJob, Project, ProjectStatus, ReviewStatus, SubtitleEntry
from app.providers import (
    AnthropicTranslationProvider,
    ConnectionValidationResult,
    GeminiTranslationProvider,
    OpenAITranslationProvider,
    ProviderRateLimitError,
    SubtitleCueInput,
    TranslatedCueResult,
    TranslationBatchRequest,
    TranslationProvider,
)
from app.services.translation import (
    generate_project_translation_bible,
    retranslate_single_entry,
    run_project_translation_job,
)


def _sample_batch_request() -> TranslationBatchRequest:
    return TranslationBatchRequest(
        items=[
            SubtitleCueInput(id="cue-1", sequence_number=1, text="How are you?"),
            SubtitleCueInput(id="cue-2", sequence_number=2, text="I'm fine, thanks."),
        ],
        context_before=["Previously on the show."],
        context_after=["Let's go outside."],
        source_language="en",
        target_language="fr",
        style="natural",
        register="neutral",
        system_prompt="Tu es un traducteur audiovisuel.",
    )


def test_gemini_provider_translate_and_validate() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "gemini-key-test"
        if request.method == "GET":
            return httpx.Response(200, json={"name": "models/gemini-2.5-flash"})
        body = json.loads(request.content.decode("utf-8"))
        user_text = body["contents"][0]["parts"][0]["text"]
        assert "start_time" not in user_text
        assert "context_before" in user_text
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "translations": [
                                                {"id": "cue-1", "translated_text": "Comment vas-tu ?"},
                                                {"id": "cue-2", "translated_text": "Je vais bien, merci."},
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    provider = GeminiTranslationProvider(
        api_key="gemini-key-test",
        model="gemini-2.5-flash",
        transport=httpx.MockTransport(handler),
    )
    check = provider.validate_connection()
    assert check.ok is True
    assert check.status == "connected"

    results = provider.translate(_sample_batch_request())
    assert [r.translated_text for r in results] == ["Comment vas-tu ?", "Je vais bien, merci."]


def test_openai_provider_translate_and_rate_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer sk-openai-test"
        if request.method == "GET":
            return httpx.Response(401, json={"error": {"message": "Invalid key"}})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "translations": [
                                        {"id": "cue-1", "translated_text": "Ça va ?"},
                                        {"id": "cue-2", "translated_text": "Très bien, merci."},
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    provider = OpenAITranslationProvider(
        api_key="sk-openai-test",
        transport=httpx.MockTransport(handler),
    )
    bad_check = provider.validate_connection()
    assert bad_check.ok is False
    assert bad_check.status == "auth_error"

    results = provider.translate(_sample_batch_request())
    assert results[0].id == "cue-1"
    assert results[0].translated_text == "Ça va ?"

    rate_limited = OpenAITranslationProvider(
        api_key="sk-openai-test",
        transport=httpx.MockTransport(lambda _req: httpx.Response(429, text="rate limit")),
    )
    with pytest.raises(ProviderRateLimitError) as exc_info:
        rate_limited.translate(_sample_batch_request())
    assert exc_info.value.retryable is True


def test_anthropic_provider_handles_code_fenced_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "sk-ant-test"
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        fenced = (
            "```json\n"
            + json.dumps(
                {
                    "translations": [
                        {"id": "cue-1", "translated_text": "Comment allez-vous ?"},
                        {"id": "cue-2", "translated_text": "Je vais bien, je vous remercie."},
                    ]
                }
            )
            + "\n```"
        )
        return httpx.Response(200, json={"content": [{"type": "text", "text": fenced}]})

    provider = AnthropicTranslationProvider(
        api_key="sk-ant-test",
        transport=httpx.MockTransport(handler),
    )
    assert provider.validate_connection().ok is True
    results = provider.translate(_sample_batch_request())
    assert len(results) == 2
    assert results[1].translated_text == "Je vais bien, je vous remercie."


class _FlakyBatchProvider(TranslationProvider):
    provider_name = "gemini"

    def __init__(self, *, fail_on_call: int | None = None, fail_retryable: bool = False) -> None:
        self.calls: list[TranslationBatchRequest] = []
        self.fail_on_call = fail_on_call
        self.fail_retryable = fail_retryable
        self._attempt_counter = 0

    def get_available_models(self) -> list[str]:
        return ["gemini-2.5-flash"]

    def validate_connection(self) -> ConnectionValidationResult:
        return ConnectionValidationResult(True, "connected", "ok", self.provider_name)

    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        self._attempt_counter += 1
        if self.fail_on_call == self._attempt_counter:
            if self.fail_retryable:
                raise ProviderRateLimitError("temporary 429")
            raise RuntimeError("hard failure mid-job")
        self.calls.append(request)
        return [
            TranslatedCueResult(id=item.id, translated_text=f"FR({item.text})")
            for item in request.items
        ]


def test_batch_engine_context_resume_and_immutable_timings(
    db_session: Session,
) -> None:
    project = Project(
        name="Batch Resume Test",
        source_file="batch.srt",
        source_language="en",
        target_language="fr",
        ai_provider="gemini",
    )
    db_session.add(project)
    db_session.flush()

    # Create 7 cues and configure batch_size=5 -> 2 batches (5 + 2)
    from app.api.v1.settings import get_or_create_settings

    settings = get_or_create_settings(db_session)
    settings.batch_size = 5

    cues = [
        SubtitleEntry(
            project_id=project.id,
            sequence_number=i,
            start_time=i * 2000,
            end_time=i * 2000 + 1500,
            original_text=f"Line {i}",
        )
        for i in range(1, 8)
    ]
    db_session.add_all(cues)

    job1 = ProcessingJob(project_id=project.id, job_type=JobType.TRANSLATION)
    db_session.add(job1)
    db_session.commit()

    # Run 1: succeeds on batch 1 (5 cues), fails hard on batch 2
    failing_provider = _FlakyBatchProvider(fail_on_call=2, fail_retryable=False)
    finished_job1 = run_project_translation_job(
        db_session,
        project.id,
        job1.id,
        mode="resume",
        provider_instance=failing_provider,
        inter_batch_delay=0,
        base_backoff_seconds=0,
    )
    assert finished_job1.status == JobStatus.FAILED
    assert "hard failure" in (finished_job1.error_message or "")

    # Verify batch 1 was committed and preserved in DB!
    db_session.expire_all()
    saved_cues = db_session.query(SubtitleEntry).order_by(SubtitleEntry.sequence_number).all()
    assert all(c.translated_text == f"FR(Line {c.sequence_number})" for c in saved_cues[:5])
    assert all(c.translated_text == "" for c in saved_cues[5:])

    # Run 2: resume translates ONLY the remaining 2 cues, with context from batch 1!
    job2 = ProcessingJob(project_id=project.id, job_type=JobType.TRANSLATION)
    db_session.add(job2)
    db_session.commit()

    resume_provider = _FlakyBatchProvider(fail_on_call=1, fail_retryable=True)
    finished_job2 = run_project_translation_job(
        db_session,
        project.id,
        job2.id,
        mode="resume",
        provider_instance=resume_provider,
        inter_batch_delay=0,
        base_backoff_seconds=0,
    )
    assert finished_job2.status == JobStatus.COMPLETED
    assert finished_job2.progress == 100
    assert len(resume_provider.calls) == 1
    assert [i.sequence_number for i in resume_provider.calls[0].items] == [6, 7]
    assert len(resume_provider.calls[0].context_before) == 5
    assert "FR(Line 5)" in resume_provider.calls[0].context_before[-1]

    # Timings & sequence numbers remained completely untouched
    db_session.expire_all()
    final_cues = db_session.query(SubtitleEntry).order_by(SubtitleEntry.sequence_number).all()
    for i, cue in enumerate(final_cues, start=1):
        assert cue.sequence_number == i
        assert cue.start_time == i * 2000
        assert cue.end_time == i * 2000 + 1500
        assert cue.translated_text == f"FR(Line {i})"

    # Single entry retranslation works with context before + after
    single_provider = _FlakyBatchProvider()
    retranslated = retranslate_single_entry(
        db_session,
        project.id,
        final_cues[3].id,
        provider_instance=single_provider,
    )
    assert retranslated.translated_text == "FR(Line 4)"
    assert len(single_provider.calls[0].context_before) == 3
    assert len(single_provider.calls[0].context_after) == 3


def test_translate_endpoint_queues_job_and_guards_provider(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    srt_content = b"1\n00:00:01,000 --> 00:00:03,000\nHello there.\n"
    imp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("hello.srt", srt_content, "application/x-subrip")},
        data={"name": "API Translate Test", "ai_provider": "gemini"},
    )
    assert imp.status_code == 201
    project_id = imp.json()["project"]["id"]

    # Fails cleanly when provider has no API key
    no_key_resp = client.post(f"/api/v1/projects/{project_id}/translate", json={"mode": "resume"})
    assert no_key_resp.status_code == 400

    # Configure and activate Gemini key
    put_key = client.put(
        "/api/v1/providers/gemini",
        json={"api_key": "AIzaSy-test-key-123456", "active": True},
    )
    assert put_key.status_code == 200

    dispatched: list[tuple[uuid.UUID, uuid.UUID]] = []

    def fake_dispatch(
        project_id,
        job_id,
        mode,
        provider_override,
        model_override,
        use_two_pass,
        entry_ids,
    ):
        dispatched.append((project_id, job_id))

    monkeypatch.setattr("app.api.v1.translation.dispatch_translation_task", fake_dispatch)

    queued = client.post(
        f"/api/v1/projects/{project_id}/translate",
        json={"mode": "resume", "model": "gemini-2.5-pro", "use_two_pass": True},
    )
    assert queued.status_code == 202
    assert queued.json()["status"] == "queued"
    assert queued.json()["job_type"] == "translation"
    assert len(dispatched) == 1

    # Duplicate translation while already queued returns 409 Conflict
    dup = client.post(f"/api/v1/projects/{project_id}/translate", json={"mode": "resume"})
    assert dup.status_code == 409

    # Cleanup
    client.delete(f"/api/v1/projects/{project_id}")


def test_fetch_remote_models_and_gpt5_omits_temperature() -> None:
    seen_openai_payloads: list[dict] = []

    def openai_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "gpt-5"},
                        {"id": "gpt-5-mini"},
                        {"id": "gpt-4.1"},
                        {"id": "whisper-1"},
                        {"id": "text-embedding-3-large"},
                        {"id": "gpt-4o-realtime-preview"},
                        {"id": "o4-mini"},
                    ]
                },
            )
        payload = json.loads(request.content.decode("utf-8"))
        seen_openai_payloads.append(payload)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "translations": [
                                        {"id": "cue-1", "translated_text": "Salut ?"},
                                        {"id": "cue-2", "translated_text": "Bien, merci."},
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    openai_provider = OpenAITranslationProvider(
        api_key="sk-test",
        model="gpt-5",
        transport=httpx.MockTransport(openai_handler),
    )
    openai_models = openai_provider.fetch_remote_models()
    assert "gpt-5" in openai_models
    assert "o4-mini" in openai_models
    assert "whisper-1" not in openai_models
    assert "text-embedding-3-large" not in openai_models
    assert "gpt-4o-realtime-preview" not in openai_models

    openai_provider.translate(_sample_batch_request())
    assert len(seen_openai_payloads) == 1
    assert "temperature" not in seen_openai_payloads[0]

    gpt6_provider = OpenAITranslationProvider(
        api_key="sk-test",
        model="gpt-6-luna",
        transport=httpx.MockTransport(openai_handler),
    )
    gpt6_provider.translate(_sample_batch_request())
    assert len(seen_openai_payloads) == 2
    assert "temperature" not in seen_openai_payloads[1]
    assert seen_openai_payloads[1].get("reasoning_effort") == "low"

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-2.5-pro",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/text-embedding-004",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            },
        )

    gemini_provider = GeminiTranslationProvider(
        api_key="gemini-test",
        transport=httpx.MockTransport(gemini_handler),
    )
    assert gemini_provider.fetch_remote_models() == ["gemini-2.5-pro"]

    def anthropic_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "claude-sonnet-4-20250514"},
                    {"id": "claude-opus-4-20250514"},
                ]
            },
        )

    anthropic_provider = AnthropicTranslationProvider(
        api_key="sk-ant-test",
        transport=httpx.MockTransport(anthropic_handler),
    )
    assert anthropic_provider.fetch_remote_models() == [
        "claude-sonnet-4-20250514",
        "claude-opus-4-20250514",
    ]


def test_custom_model_can_be_saved_via_providers_api(client: TestClient) -> None:
    resp = client.put(
        "/api/v1/providers/openai",
        json={"selected_model": "gpt-5.2-custom-preview"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["selected_model"] == "gpt-5.2-custom-preview"
    assert "gpt-5.2-custom-preview" in body["available_models"]


class _TwoPassProvider(TranslationProvider):
    provider_name = "openai"

    def __init__(self) -> None:
        self.bible_calls = 0
        self.translate_calls: list[TranslationBatchRequest] = []

    def get_available_models(self) -> list[str]:
        return ["gpt-5-mini"]

    def validate_connection(self) -> ConnectionValidationResult:
        return ConnectionValidationResult(True, "connected", "ok", self.provider_name)

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> str:
        self.bible_calls += 1
        return "Personnages: Franklin (tutoiement avec Leon)\nGlossaire: plug -> fournisseur"

    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        self.translate_calls.append(request)
        results: list[TranslatedCueResult] = []
        for item in request.items:
            if item.sequence_number == 1:
                # Return untranslated long text to trigger automatic needs_review check
                results.append(TranslatedCueResult(id=item.id, translated_text=item.text))
            else:
                results.append(TranslatedCueResult(id=item.id, translated_text=f"Traduit {item.sequence_number}"))
        return results


def test_two_pass_translation_bible_and_quality_checks(db_session: Session) -> None:
    project = Project(
        name="Two Pass Drama",
        source_file="episode.srt",
        source_language="en",
        target_language="fr",
        ai_provider="openai",
    )
    db_session.add(project)
    db_session.flush()

    from app.api.v1.settings import get_or_create_settings

    settings = get_or_create_settings(db_session)
    settings.batch_size = 10

    cues = [
        SubtitleEntry(
            project_id=project.id,
            sequence_number=i,
            start_time=i * 3000,
            end_time=i * 3000 + 2500,
            original_text=(
                "This is a deliberately long English sentence left untouched."
                if i == 1
                else f"Franklin speaks to Leon line {i}."
            ),
        )
        for i in range(1, 17)
    ]
    db_session.add_all(cues)

    job = ProcessingJob(project_id=project.id, job_type=JobType.TRANSLATION)
    db_session.add(job)
    db_session.commit()

    provider = _TwoPassProvider()
    finished = run_project_translation_job(
        db_session,
        project.id,
        job.id,
        mode="resume",
        use_two_pass=True,
        provider_instance=provider,
        inter_batch_delay=0,
        base_backoff_seconds=0,
    )
    assert finished.status == JobStatus.COMPLETED
    assert provider.bible_calls == 1
    assert len(provider.translate_calls) == 2

    # Bible was persisted on project and injected into Pass 2 prompts via build_system_prompt
    from app.providers.protocol import build_system_prompt

    db_session.expire_all()
    reloaded = db_session.get(Project, project.id)
    assert reloaded is not None
    assert "Glossaire: plug -> fournisseur" in reloaded.translation_bible
    assert "Glossaire: plug -> fournisseur" in provider.translate_calls[0].extra_params["translation_bible"]
    assert "Glossaire: plug -> fournisseur" in build_system_prompt(provider.translate_calls[0])

    # Cue 1 was automatically flagged as needs_review because it stayed identical to long source text
    saved_cues = db_session.query(SubtitleEntry).order_by(SubtitleEntry.sequence_number).all()
    assert saved_cues[0].review_status == ReviewStatus.NEEDS_REVIEW
    assert saved_cues[1].review_status == ReviewStatus.DRAFT

    # Manual regenerate_project_translation_bible works too
    bible_text = generate_project_translation_bible(
        db_session,
        project.id,
        provider_instance=provider,
    )
    assert "Franklin" in bible_text
    assert provider.bible_calls == 2


def test_partial_batch_recovery_and_non_verbal_symbol_preservation() -> None:
    from app.providers.protocol import parse_translation_response
    from app.services.translation.engine import translate_batch_with_retries

    class _PartialThenCompleteProvider(TranslationProvider):
        provider_name = "openai"

        def __init__(self) -> None:
            self.item_counts: list[int] = []

        def get_available_models(self) -> list[str]:
            return ["gpt-4.1-mini"]

        def validate_connection(self) -> ConnectionValidationResult:
            return ConnectionValidationResult(True, "connected", "ok", self.provider_name)

        def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
            self.item_counts.append(len(request.items))
            if len(request.items) == 4:
                # Omit cue "2" ('♪♪') and cue "3" ('Ice cream!') on first call
                raw = json.dumps(
                    {
                        "translations": [
                            {"id": "1", "translated_text": "(conversations indistinctes)"},
                            {"id": "4", "translated_text": "Allez, viens !"},
                        ]
                    }
                )
                return parse_translation_response(raw, request.items)
            # Focused retry receives ONLY the 1 remaining dialogue cue ("3")!
            raw = json.dumps(
                {
                    "translations": [
                        {"id": item.id, "translated_text": f"FR:{item.text}"}
                        for item in request.items
                    ]
                }
            )
            return parse_translation_response(raw, request.items)

    req = TranslationBatchRequest(
        items=[
            SubtitleCueInput(id="1", sequence_number=1, text="(indistinct conversations)"),
            SubtitleCueInput(id="2", sequence_number=2, text="♪♪"),
            SubtitleCueInput(id="3", sequence_number=3, text="Ice cream!"),
            SubtitleCueInput(id="4", sequence_number=4, text="Come on!"),
        ],
        context_before=[],
        context_after=[],
        source_language="en",
        target_language="fr",
        style="natural",
        register="neutral",
        system_prompt="Traducteur.",
    )
    provider = _PartialThenCompleteProvider()
    results = translate_batch_with_retries(provider, req, max_attempts=3, base_backoff_seconds=0)

    assert provider.item_counts == [4, 1]
    assert [r.translated_text for r in results] == [
        "(conversations indistinctes)",
        "♪♪",
        "FR:Ice cream!",
        "Allez, viens !",
    ]


def test_batch_splits_automatically_on_truncated_json() -> None:
    from app.providers.protocol import parse_translation_response
    from app.services.translation.engine import translate_batch_with_retries

    class _TruncatingOnLargeBatchProvider(TranslationProvider):
        provider_name = "openai"

        def __init__(self) -> None:
            self.call_sizes: list[int] = []

        def get_available_models(self) -> list[str]:
            return ["gpt-4.1-mini"]

        def validate_connection(self) -> ConnectionValidationResult:
            return ConnectionValidationResult(True, "connected", "ok", self.provider_name)

        def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
            self.call_sizes.append(len(request.items))
            if len(request.items) > 2:
                return parse_translation_response('{"translations": [{"id": "1"', request.items)
            raw = json.dumps(
                {
                    "translations": [
                        {"id": item.id, "translated_text": f"OK-{item.id}"}
                        for item in request.items
                    ]
                }
            )
            return parse_translation_response(raw, request.items)

    req = TranslationBatchRequest(
        items=[
            SubtitleCueInput(id=str(i), sequence_number=i, text=f"Dialogue {i}")
            for i in range(1, 5)
        ],
        context_before=[],
        context_after=[],
        source_language="en",
        target_language="fr",
        style="natural",
        register="neutral",
        system_prompt="Traducteur.",
    )
    provider = _TruncatingOnLargeBatchProvider()
    results = translate_batch_with_retries(provider, req, max_attempts=2, base_backoff_seconds=0)

    assert [r.translated_text for r in results] == ["OK-1", "OK-2", "OK-3", "OK-4"]
    assert 2 in provider.call_sizes


def test_parse_response_recovers_from_id_typo_on_exact_length_match() -> None:
    from app.providers.protocol import parse_translation_response

    expected = [
        SubtitleCueInput(id="abc-1", sequence_number=1, text="Hello"),
        SubtitleCueInput(id="abc-2", sequence_number=2, text="World"),
    ]
    raw = json.dumps(
        {
            "translations": [
                {"id": "abc-1", "translated_text": "Bonjour"},
                {"id": "abc-2-typo", "translated_text": "Monde"},
            ]
        }
    )
    results = parse_translation_response(raw, expected)
    assert [r.id for r in results] == ["abc-1", "abc-2"]
    assert [r.translated_text for r in results] == ["Bonjour", "Monde"]


def test_rate_limit_vs_insufficient_quota_and_retry_after() -> None:
    from app.providers.protocol import ProviderError, build_rate_limit_error
    from app.services.translation.engine import translate_batch_with_retries

    # 1. Hard billing quota exhausted -> non-retryable ProviderError
    quota_resp = httpx.Response(
        429,
        json={
            "error": {
                "message": "You exceeded your current quota, please check your plan and billing details.",
                "type": "insufficient_quota",
                "code": "insufficient_quota",
            }
        },
    )
    quota_err = build_rate_limit_error("OpenAI", quota_resp)
    assert isinstance(quota_err, ProviderError)
    assert quota_err.retryable is False
    assert "épuisé" in str(quota_err)

    no_credits_resp = httpx.Response(
        429,
        json={
            "error": {
                "message": "You have no credits remaining. Add credits to continue using the API.",
                "type": "insufficient_quota",
                "code": "billing_not_active",
            }
        },
    )
    no_credits_err = build_rate_limit_error("OpenAI", no_credits_resp)
    assert no_credits_err.retryable is False
    assert "épuisé" in str(no_credits_err)

    # 2. Transient TPM rate limit with x-ratelimit-reset-tokens header -> retryable with parsed delay
    tpm_resp = httpx.Response(
        429,
        headers={"x-ratelimit-reset-tokens": "14.5s"},
        json={
            "error": {
                "message": "Rate limit reached for gpt-4.1 on tokens per min (TPM). Please try again in 14.5s.",
                "code": "rate_limit_exceeded",
            }
        },
    )
    tpm_err = build_rate_limit_error("OpenAI", tpm_resp)
    assert isinstance(tpm_err, ProviderRateLimitError)
    assert tpm_err.retryable is True
    assert tpm_err.retry_after_seconds == pytest.approx(14.5)

    # 3. Engine survives 4 consecutive transient 429s and succeeds on attempt 5
    class _RateLimitedProvider(TranslationProvider):
        provider_name = "openai"

        def __init__(self) -> None:
            self.calls = 0

        def get_available_models(self) -> list[str]:
            return ["gpt-4.1"]

        def validate_connection(self) -> ConnectionValidationResult:
            return ConnectionValidationResult(True, "connected", "ok", self.provider_name)

        def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
            self.calls += 1
            if self.calls <= 4:
                raise ProviderRateLimitError("TPM hit", retry_after_seconds=5.0)
            return [TranslatedCueResult(id=item.id, translated_text="OK") for item in request.items]

    rl_provider = _RateLimitedProvider()
    res = translate_batch_with_retries(
        rl_provider,
        _sample_batch_request(),
        max_attempts=3,
        max_rate_limit_retries=6,
        base_backoff_seconds=0,
    )
    assert rl_provider.calls == 5
    assert [r.translated_text for r in res] == ["OK", "OK"]


def test_cost_estimate_endpoint_and_model_comparison(client: TestClient) -> None:
    # Build a 20-cue SRT so Pass 1 (>=15 cues) and Pass 2 are both modeled
    srt_blocks = []
    for i in range(1, 21):
        start_total = i * 3
        end_total = start_total + 2
        sm, ss = divmod(start_total, 60)
        em, es = divmod(end_total, 60)
        srt_blocks.append(
            f"{i}\n00:{sm:02d}:{ss:02d},000 --> 00:{em:02d}:{es:02d},000\n"
            f"Franklin speaks to Leon about the neighborhood business line {i}."
        )
    srt_bytes = "\n\n".join(srt_blocks).encode("utf-8")

    imp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("episode.srt", srt_bytes, "application/x-subrip")},
        data={"name": "Cost Estimate Episode", "ai_provider": "openai"},
    )
    assert imp.status_code == 201
    project_id = imp.json()["project"]["id"]

    est_luna = client.get(
        f"/api/v1/projects/{project_id}/cost-estimate",
        params={"provider": "openai", "model": "gpt-6-luna", "mode": "all", "use_two_pass": "true"},
    )
    assert est_luna.status_code == 200
    data = est_luna.json()
    assert data["cues_to_translate"] == 20
    assert data["includes_pass1_bible"] is True
    assert data["selected"]["model"] == "gpt-6-luna"
    assert data["selected"]["estimated_cost_usd"] > 0
    assert len(data["comparisons"]) >= 8

    # Verify Luna is dramatically cheaper than Astra for the exact same project
    by_model = {item["model"]: item for item in data["comparisons"]}
    assert by_model["gpt-6-luna"]["estimated_cost_usd"] < by_model["gpt-6.2-sol"]["estimated_cost_usd"]
    assert by_model["gpt-6.2-sol"]["estimated_cost_usd"] < by_model["gpt-6.2-astra"]["estimated_cost_usd"]

    # Cleanup
    client.delete(f"/api/v1/projects/{project_id}")
