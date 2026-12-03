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


def test_export_video_soft_sub_mkv_and_mp4(client: TestClient, tmp_path) -> None:
    import subprocess
    from app.services.video import probe_video_subtitles

    # Create a tiny valid 2-second MP4 with real FFmpeg
    sample_mp4 = tmp_path / "sample.mp4"
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=320x240:d=2",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(sample_mp4),
        ],
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0

    srt_bytes = (
        "1\n00:00:00,200 --> 00:00:01,500\nHello world!\n"
    ).encode("utf-8")

    imp = client.post(
        "/api/v1/projects/import-video",
        files={
            "file": ("clip.mp4", sample_mp4.read_bytes(), "video/mp4"),
            "srt_file": ("clip.srt", srt_bytes, "application/x-subrip"),
        },
        data={"name": "SoftSub Test Clip", "ai_provider": "openai"},
    )
    assert imp.status_code == 201
    pid = imp.json()["project"]["id"]

    # Add French translation to cue #1
    cues = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    upd = client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[0]['id']}",
        json={"translated_text": "Bonjour le monde !"},
    )
    assert upd.status_code == 200

    # 1. Export MKV with FR (default) + EN (secondary)
    mkv_resp = client.post(
        f"/api/v1/projects/{pid}/export/video",
        json={
            "container": "mkv",
            "track": "translated",
            "include_original_track": True,
            "fallback_to_original": True,
        },
    )
    assert mkv_resp.status_code == 200
    mkv_data = mkv_resp.json()
    assert mkv_data["container"] == "mkv"
    assert mkv_data["subtitle_tracks_added"] == 2
    assert mkv_data["file_size_bytes"] > 0

    mkv_dl = client.get(mkv_data["download_url"])
    assert mkv_dl.status_code == 200
    mkv_out = tmp_path / "downloaded.mkv"
    mkv_out.write_bytes(mkv_dl.content)

    tracks = probe_video_subtitles(mkv_out)
    assert len(tracks) == 2
    assert tracks[0].language == "fr"
    assert tracks[0].is_default is True
    assert tracks[1].language == "en"

    # 2. Export MP4 with FR mov_text track
    mp4_resp = client.post(
        f"/api/v1/projects/{pid}/export/video",
        json={
            "container": "mp4",
            "track": "translated",
            "include_original_track": False,
            "fallback_to_original": True,
        },
    )
    assert mp4_resp.status_code == 200
    mp4_data = mp4_resp.json()
    assert mp4_data["subtitle_tracks_added"] == 1
    mp4_dl = client.get(mp4_data["download_url"])
    assert mp4_dl.status_code == 200
    mp4_out = tmp_path / "downloaded.mp4"
    mp4_out.write_bytes(mp4_dl.content)
    mp4_tracks = probe_video_subtitles(mp4_out)
    assert len(mp4_tracks) == 1
    assert mp4_tracks[0].language == "fr"
    assert mp4_tracks[0].codec_name == "mov_text"

    # Cleanup
    client.delete(f"/api/v1/projects/{pid}")
