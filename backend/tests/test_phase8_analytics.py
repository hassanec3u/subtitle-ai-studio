from __future__ import annotations

import json
import uuid

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import JobStatus, JobType, ProcessingJob, Project, SubtitleEntry, TokenUsageLog
from app.providers.openai_provider import OpenAITranslationProvider
from app.services.translation.engine import run_project_translation_job

SAMPLE_SRT = "\n\n".join(
    f"{i}\n00:00:{i*2:02d},000 --> 00:00:{i*2+1:02d},500\nDialogue line number {i}."
    for i in range(1, 17)
) + "\n"


def test_exact_openai_token_usage_recorded_and_aggregated(
    client: TestClient, db_session: Session
) -> None:
    # 1. Create a Series and import an SRT episode inside it
    s_resp = client.post("/api/v1/series", json={"name": "Analytics Show S01"})
    assert s_resp.status_code == 201
    series_id = uuid.UUID(s_resp.json()["id"])

    imp = client.post(
        "/api/v1/projects/import-srt",
        data={"name": "Episode 01", "source_language": "en", "target_language": "fr"},
        files={"file": ("ep01.srt", SAMPLE_SRT.encode("utf-8"), "application/x-subrip")},
    )
    assert imp.status_code == 201
    project_id = uuid.UUID(imp.json()["project"]["id"])

    project = db_session.get(Project, project_id)
    assert project is not None
    project.series_id = series_id
    db_session.commit()

    # 2. Mock OpenAI HTTP responses with realistic prompt/cached/completion/reasoning usage
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        # Pass 1 (Bible) has no response_format; Pass 2 (batch) uses json_object
        if "response_format" not in body:
            return httpx.Response(
                200,
                json={
                    "model": "gpt-6-luna",
                    "choices": [{"message": {"content": "TON : Naturel.\nGLOSSAIRE : RAS."}}],
                    "usage": {
                        "prompt_tokens": 500,
                        "completion_tokens": 120,
                        "total_tokens": 620,
                        "prompt_tokens_details": {"cached_tokens": 0},
                        "completion_tokens_details": {"reasoning_tokens": 20},
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "translations": [
                                        {"id": str(i), "text": f"Réplique traduite {i}."}
                                        for i in range(1, 17)
                                    ]
                                }
                            )
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 200,
                    "total_tokens": 1200,
                    "prompt_tokens_details": {"cached_tokens": 600},
                    "completion_tokens_details": {"reasoning_tokens": 40},
                },
            },
        )

    provider = OpenAITranslationProvider(
        api_key="sk-test-key",
        model="gpt-6-luna",
        transport=httpx.MockTransport(_mock_handler),
    )

    job = ProcessingJob(
        project_id=project_id,
        job_type=JobType.TRANSLATION,
        status=JobStatus.QUEUED,
        progress=0,
    )
    db_session.add(job)
    db_session.commit()

    completed_job = run_project_translation_job(
        db_session,
        project_id=project_id,
        job_id=job.id,
        mode="all",
        model_override="gpt-6-luna",
        use_two_pass=True,
        provider_instance=provider,
        inter_batch_delay=0.0,
        base_backoff_seconds=0.0,
    )
    assert completed_job.status == JobStatus.COMPLETED

    # 3. Verify Analytics Overview reflects exact Pass 1 + Pass 2 tokens & cache savings
    ov = client.get("/api/v1/analytics/overview", params={"period": "all"})
    assert ov.status_code == 200, ov.text
    data = ov.json()
    summary = data["summary"]
    assert summary["total_calls"] == 2
    assert summary["prompt_tokens"] == 1500
    assert summary["cached_tokens"] == 600
    assert summary["uncached_prompt_tokens"] == 900
    assert summary["completion_tokens"] == 320
    assert summary["reasoning_tokens"] == 60
    assert summary["total_tokens"] == 1820
    assert summary["cache_hit_rate_pct"] == 40.0
    assert summary["cache_savings_usd"] > 0
    assert summary["exact_cost_usd"] == summary["total_cost_usd"]
    assert summary["estimated_cost_usd"] == 0.0
    assert len(data["by_model"]) == 1
    assert data["by_model"][0]["model"] == "gpt-6-luna"
    assert len(data["by_project"]) == 1
    assert len(data["by_series"]) == 1
    assert data["by_series"][0]["series_name"] == "Analytics Show S01"
    assert len(data["recent_calls"]) == 2

    # 4. Verify CSV Export streams clean UTF-8 CSV
    csv_resp = client.get("/api/v1/analytics/export-csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "gpt-6-luna" in csv_resp.text
    assert "Episode 01" in csv_resp.text


def test_legacy_backfill_and_clear_only_estimated(
    client: TestClient, db_session: Session
) -> None:
    # Create an already-translated project with 0 TokenUsageLog rows
    imp = client.post(
        "/api/v1/projects/import-srt",
        data={"name": "Legacy Movie", "source_language": "en", "target_language": "fr"},
        files={"file": ("legacy.srt", SAMPLE_SRT.encode("utf-8"), "application/x-subrip")},
    )
    pid = uuid.UUID(imp.json()["project"]["id"])
    cues = db_session.query(SubtitleEntry).filter(SubtitleEntry.project_id == pid).all()
    for c in cues:
        c.translated_text = "Traduction existante"
    db_session.commit()

    ov1 = client.get("/api/v1/analytics/overview").json()
    assert ov1["untracked_legacy_projects"] == 1

    # Backfill legacy estimate
    bf = client.post("/api/v1/analytics/backfill-legacy")
    assert bf.status_code == 200, bf.text
    assert bf.json()["backfilled_projects"] == 1
    assert bf.json()["estimated_total_usd"] > 0

    ov2 = client.get("/api/v1/analytics/overview").json()
    assert ov2["untracked_legacy_projects"] == 0
    assert ov2["has_estimated_rows"] is True
    assert ov2["summary"]["estimated_cost_usd"] > 0

    # Add 1 exact row, then clear only_estimated=true -> exact row must survive!
    db_session.add(
        TokenUsageLog(
            project_id=pid,
            project_name_snapshot="Legacy Movie",
            provider="openai",
            model="gpt-6-luna",
            operation="single_retranslate",
            cues_count=1,
            prompt_tokens=100,
            cached_tokens=0,
            completion_tokens=20,
            reasoning_tokens=0,
            total_tokens=120,
            cost_usd=0.00002,
            cost_eur=0.000018,
            cache_savings_usd=0.0,
            duration_ms=400,
            is_estimated=False,
        )
    )
    db_session.commit()

    clr = client.delete("/api/v1/analytics/logs", params={"only_estimated": "true"})
    assert clr.status_code == 200
    assert clr.json()["deleted"] == 1

    ov3 = client.get("/api/v1/analytics/overview").json()
    assert ov3["has_estimated_rows"] is False
    assert ov3["summary"]["total_calls"] == 1
    assert ov3["summary"]["exact_cost_usd"] > 0
