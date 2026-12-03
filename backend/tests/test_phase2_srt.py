from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services.subtitle import (
    SrtParseError,
    ms_to_srt_timecode,
    parse_srt_bytes,
    srt_timecode_to_ms,
)


SAMPLE_SRT = (
    "\ufeff1\r\n"
    "00:00:01,500 --> 00:00:04,200\r\n"
    "Hello, how are you doing today?\r\n"
    "\r\n"
    "2\r\n"
    "00:00:04,000 --> 00:00:07,500\r\n"
    "I am fine, thank you.\r\n"
    "This is a second line that is intentionally quite long to test character limits.\r\n"
    "\r\n"
    "3\r\n"
    "00:00:08,000 --> 00:00:10,250\r\n"
    "Let's begin the mission.\r\n"
)


def test_timecode_roundtrip() -> None:
    ms = srt_timecode_to_ms("01:23:45,678")
    assert ms == ((1 * 3600) + (23 * 60) + 45) * 1000 + 678
    assert ms_to_srt_timecode(ms) == "01:23:45,678"

    with pytest.raises(ValueError):
        srt_timecode_to_ms("00:75:00,000")


def test_parse_srt_with_bom_crlf_and_overlap() -> None:
    result = parse_srt_bytes(SAMPLE_SRT.encode("utf-8"))
    assert len(result.cues) == 3
    assert result.detected_language == "en"
    assert result.overlap_count == 1
    assert result.total_duration_ms == 10250
    assert result.cues[0].start_time == 1500
    assert "\n" in result.cues[1].text


def test_parse_srt_invalid_raises() -> None:
    with pytest.raises(SrtParseError):
        parse_srt_bytes(b"not a valid srt file at all")


def test_import_srt_list_edit_shift_and_cleanup(client: TestClient) -> None:
    # 1. Reject wrong file extension
    bad_ext = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("script.txt", b"hello", "text/plain")},
        data={"name": "Bad Ext"},
    )
    assert bad_ext.status_code == 400

    # 2. Reject malformed SRT
    bad_srt = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("broken.srt", b"garbage content", "application/x-subrip")},
        data={"name": "Broken SRT"},
    )
    assert bad_srt.status_code == 422

    # 3. Valid SRT upload
    resp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("episode_01.srt", SAMPLE_SRT.encode("utf-8"), "application/x-subrip")},
        data={
            "name": "Pilot Episode",
            "source_language": "auto",
            "target_language": "fr",
            "ai_provider": "openai",
            "translation_style": "natural",
            "translation_register": "neutral",
        },
    )
    assert resp.status_code == 201
    imported = resp.json()
    project_id = imported["project"]["id"]
    assert imported["subtitle_count"] == 3
    assert imported["detected_language"] == "en"
    assert imported["overlap_count"] == 1
    assert imported["project"]["subtitle_count"] == 3

    # Verify uploaded file exists in storage
    upload_dir = get_settings().storage_root / "uploads" / project_id
    assert (upload_dir / "episode_01.srt").exists()

    # Verify processing job recorded in /api/v1/jobs
    jobs_resp = client.get("/api/v1/jobs", params={"project_id": project_id})
    assert jobs_resp.status_code == 200
    jobs = jobs_resp.json()
    assert len(jobs) == 1
    assert jobs[0]["job_type"] == "srt_parse"
    assert jobs[0]["status"] == "completed"
    assert jobs[0]["progress"] == 100

    # 4. List subtitles + stats + issues filter
    list_resp = client.get(f"/api/v1/projects/{project_id}/subtitles")
    assert list_resp.status_code == 200
    listing = list_resp.json()
    assert listing["stats"]["total_cues"] == 3
    assert listing["stats"]["overlap_count"] == 1
    assert listing["stats"]["long_line_count"] == 1
    assert listing["items"][0]["has_overlap"] is True
    assert listing["items"][1]["has_overlap"] is True
    assert listing["items"][2]["has_overlap"] is False

    issues_resp = client.get(
        f"/api/v1/projects/{project_id}/subtitles", params={"only_issues": True}
    )
    assert issues_resp.status_code == 200
    assert issues_resp.json()["filtered_count"] == 2

    # 5. Edit a subtitle cue (fix overlap + add French translation)
    cue2_id = listing["items"][1]["id"]
    patch_resp = client.patch(
        f"/api/v1/projects/{project_id}/subtitles/{cue2_id}",
        json={
            "start_timecode": "00:00:04,300",
            "end_timecode": "00:00:07,500",
            "translated_text": "Je vais bien, merci.",
            "review_status": "approved",
        },
    )
    assert patch_resp.status_code == 200
    updated_cue = patch_resp.json()
    assert updated_cue["start_time"] == 4300
    assert updated_cue["has_overlap"] is False
    assert updated_cue["translated_text"] == "Je vais bien, merci."
    assert updated_cue["review_status"] == "approved"

    # Reject invalid timing (end < start)
    bad_timing = client.patch(
        f"/api/v1/projects/{project_id}/subtitles/{cue2_id}",
        json={"start_timecode": "00:00:09,000", "end_timecode": "00:00:05,000"},
    )
    assert bad_timing.status_code == 422

    # 6. Shift timings globally (+500 ms)
    shift_resp = client.post(
        f"/api/v1/projects/{project_id}/subtitles/shift",
        json={"offset_ms": 500},
    )
    assert shift_resp.status_code == 200
    assert shift_resp.json()["updated_count"] == 3
    assert shift_resp.json()["overlap_count"] == 0

    after_shift = client.get(f"/api/v1/projects/{project_id}/subtitles").json()
    assert after_shift["items"][0]["start_time"] == 2000

    # Reject negative shift that would push start_time below 0
    bad_shift = client.post(
        f"/api/v1/projects/{project_id}/subtitles/shift",
        json={"offset_ms": -5000},
    )
    assert bad_shift.status_code == 400

    # 7. Delete project and verify storage folder is cleaned up
    del_resp = client.delete(f"/api/v1/projects/{project_id}")
    assert del_resp.status_code == 204
    assert not upload_dir.exists()
