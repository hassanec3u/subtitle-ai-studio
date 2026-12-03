from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.subtitle import parse_srt_bytes


def test_export_srt_vtt_validation_roundtrip_and_cleanup(client: TestClient) -> None:
    srt_source = (
        "1\n00:00:01,250 --> 00:00:03,800\nHow are you doing?\n\n"
        "2\n00:00:04,100 --> 00:00:06,950\nI am fine, thank you.\n"
    ).encode("utf-8")

    imp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("scene01.srt", srt_source, "application/x-subrip")},
        data={"name": "Film Français — Scène 01", "ai_provider": "openai"},
    )
    assert imp.status_code == 201
    pid = imp.json()["project"]["id"]

    # Translate cue 1 only to test partial translation warnings
    cues = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[0]['id']}",
        json={"translated_text": "Comment ça va aujourd'hui ?"},
    )

    # Check with fallback_to_original=False -> reports 1 empty cue warning
    check_strict = client.get(
        f"/api/v1/projects/{pid}/export/check",
        params={"format": "srt", "track": "translated", "fallback_to_original": False},
    )
    assert check_strict.status_code == 200
    strict_data = check_strict.json()
    assert strict_data["can_export"] is True
    assert strict_data["empty_cues"] == 1
    assert len(strict_data["checks"]) == 6

    # Now translate cue 2 -> 100% valid with 0 warnings!
    client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[1]['id']}",
        json={"translated_text": "Je vais très bien, merci beaucoup !"},
    )

    check_ok = client.get(
        f"/api/v1/projects/{pid}/export/check",
        params={"format": "srt", "track": "translated", "fallback_to_original": False},
    )
    assert check_ok.status_code == 200
    ok_data = check_ok.json()
    assert ok_data["valid"] is True
    assert ok_data["warnings"] == []
    assert ok_data["errors"] == []
    assert ok_data["encoding"] == "UTF-8"

    # Download SRT & verify exact round-trip parsing + French UTF-8 characters
    dl_srt = client.get(
        f"/api/v1/projects/{pid}/export",
        params={"format": "srt", "track": "translated"},
    )
    assert dl_srt.status_code == 200
    assert "attachment;" in dl_srt.headers["content-disposition"]
    assert dl_srt.headers["x-export-encoding"] == "UTF-8"

    reparsed = parse_srt_bytes(dl_srt.content)
    assert len(reparsed.cues) == 2
    assert reparsed.cues[0].start_time == 1250
    assert reparsed.cues[0].end_time == 3800
    assert reparsed.cues[0].text == "Comment ça va aujourd'hui ?"
    assert reparsed.cues[1].text == "Je vais très bien, merci beaucoup !"

    # Download WebVTT (bilingual track)
    dl_vtt = client.get(
        f"/api/v1/projects/{pid}/export",
        params={"format": "vtt", "track": "bilingual"},
    )
    assert dl_vtt.status_code == 200
    vtt_text = dl_vtt.content.decode("utf-8")
    assert vtt_text.startswith("WEBVTT\n\n")
    assert "00:00:01.250 --> 00:00:03.800" in vtt_text
    assert "How are you doing?\nComment ça va aujourd'hui ?" in vtt_text

    # Verify export jobs recorded in /api/v1/jobs
    jobs = client.get("/api/v1/jobs", params={"project_id": pid}).json()
    export_jobs = [j for j in jobs if j["job_type"] == "export"]
    assert len(export_jobs) == 2
    assert all(j["status"] == "completed" and j["progress"] == 100 for j in export_jobs)

    # Verify export storage folder exists and is deleted cleanly with project
    export_dir = get_settings().storage_root / "exports" / pid
    assert export_dir.exists()

    del_resp = client.delete(f"/api/v1/projects/{pid}")
    assert del_resp.status_code == 204
    assert not export_dir.exists()


def test_export_empty_project_rejected(client: TestClient) -> None:
    created = client.post(
        "/api/v1/projects",
        json={
            "name": "Empty Draft",
            "source_file": "empty.srt",
            "source_type": "srt",
            "ai_provider": "openai",
        },
    )
    assert created.status_code == 201
    pid = created.json()["id"]

    check = client.get(f"/api/v1/projects/{pid}/export/check")
    assert check.status_code == 200
    assert check.json()["can_export"] is False

    dl = client.get(f"/api/v1/projects/{pid}/export")
    assert dl.status_code == 422

    client.delete(f"/api/v1/projects/{pid}")
