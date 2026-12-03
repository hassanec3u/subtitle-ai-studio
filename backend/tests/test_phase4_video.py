from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def _generate_video_without_subtitles(target: Path) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x240:d=2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(target),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"FFmpeg failed: {proc.stderr}"
    return target


def _generate_mkv_with_two_srt_tracks(tmp_path: Path) -> Path:
    en_srt = tmp_path / "en.srt"
    es_srt = tmp_path / "es.srt"
    en_srt.write_text(
        "1\n00:00:00,200 --> 00:00:01,500\nHello from embedded English track.\n\n"
        "2\n00:00:01,600 --> 00:00:02,800\nReady for French translation.\n",
        encoding="utf-8",
    )
    es_srt.write_text(
        "1\n00:00:00,200 --> 00:00:01,500\nHola desde la pista española.\n",
        encoding="utf-8",
    )

    out_mkv = tmp_path / "movie_with_subs.mkv"
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x240:d=3",
        "-i",
        str(es_srt),
        "-i",
        str(en_srt),
        "-map",
        "0:v",
        "-map",
        "1:s",
        "-map",
        "2:s",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:s",
        "srt",
        "-metadata:s:s:0",
        "language=spa",
        "-metadata:s:s:0",
        "title=Spanish",
        "-metadata:s:s:1",
        "language=eng",
        "-metadata:s:s:1",
        "title=English",
        str(out_mkv),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"FFmpeg MKV mux failed: {proc.stderr}"
    return out_mkv


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg binary not available")
def test_video_without_subtitles_keeps_video_and_accepts_manual_srt(
    tmp_path: Path,
    client: TestClient,
) -> None:
    mp4 = _generate_video_without_subtitles(tmp_path / "no_subs.mp4")

    # 1. Upload video with no embedded SRT -> keeps video project open with 0 cues
    resp = client.post(
        "/api/v1/projects/import-video",
        files={"file": ("no_subs.mp4", mp4.read_bytes(), "video/mp4")},
        data={"name": "Snowfall Pilot", "source_language": "en", "target_language": "fr"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    pid = data["project"]["id"]
    assert data["subtitle_count"] == 0
    assert data["subtitle_source"] == "none"
    assert len(data["warnings"]) >= 1

    # Video media playback is already available
    assert client.get(f"/api/v1/projects/{pid}/media").status_code == 200

    # 2. User attaches a manual .srt directly to the existing video project
    manual_srt = (
        "1\n00:00:00,500 --> 00:00:01,800\nManual subtitle attached cleanly.\n"
    ).encode("utf-8")
    attach = client.post(
        f"/api/v1/projects/{pid}/subtitles/import-srt",
        files={"file": ("snowfall_en.srt", manual_srt, "application/x-subrip")},
    )
    assert attach.status_code == 200, attach.text
    assert attach.json()["subtitle_count"] == 1

    cues = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    assert len(cues) == 1
    assert cues[0]["original_text"] == "Manual subtitle attached cleanly."

    assert client.delete(f"/api/v1/projects/{pid}").status_code == 204


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg binary not available")
def test_video_upload_with_optional_manual_srt_attached(
    tmp_path: Path,
    client: TestClient,
) -> None:
    mp4 = _generate_video_without_subtitles(tmp_path / "clip.mp4")
    manual_srt = b"1\n00:00:00,100 --> 00:00:01,500\nProvided alongside video.\n"

    resp = client.post(
        "/api/v1/projects/import-video",
        files={
            "file": ("clip.mp4", mp4.read_bytes(), "video/mp4"),
            "srt_file": ("clip_en.srt", manual_srt, "application/x-subrip"),
        },
        data={"name": "Video + Manual SRT", "source_language": "en", "target_language": "fr"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["subtitle_source"] == "manual_srt"
    assert data["subtitle_count"] == 1

    assert client.delete(f"/api/v1/projects/{data['project']['id']}").status_code == 204


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg binary not available")
def test_video_with_embedded_srt_extracts_instantly_and_switches_tracks(
    tmp_path: Path,
    client: TestClient,
) -> None:
    mkv = _generate_mkv_with_two_srt_tracks(tmp_path)

    resp = client.post(
        "/api/v1/projects/import-video",
        files={"file": ("movie.mkv", mkv.read_bytes(), "video/x-matroska")},
        data={
            "name": "Movie Embedded Subs",
            "source_language": "en",
            "target_language": "fr",
            "ai_provider": "gemini",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    pid = data["project"]["id"]

    assert data["subtitle_source"] == "embedded"
    assert data["subtitle_count"] == 2
    assert data["selected_track"]["language"] == "en"
    assert data["selected_track"]["subtitle_index"] == 1
    assert len(data["available_tracks"]) == 2

    tracks_resp = client.get(f"/api/v1/projects/{pid}/subtitle-tracks")
    assert tracks_resp.status_code == 200
    assert len(tracks_resp.json()) == 2

    switch_resp = client.post(
        f"/api/v1/projects/{pid}/extract-track",
        json={"subtitle_index": 0},
    )
    assert switch_resp.status_code == 200
    assert switch_resp.json()["subtitle_count"] == 1
    assert switch_resp.json()["selected_track"]["language"] == "es"

    assert client.delete(f"/api/v1/projects/{pid}").status_code == 204


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg binary not available")
def test_ac3_audio_remuxes_to_browser_aac(tmp_path: Path) -> None:
    from app.services.video import ensure_browser_playable_media, probe_media_codecs

    ac3_mp4 = tmp_path / "ac3_sample.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x240:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "ac3",
        "-ac",
        "6",
        "-shortest",
        str(ac3_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    assert probe_media_codecs(ac3_mp4) == ("h264", "ac3")

    playable = ensure_browser_playable_media(ac3_mp4)
    assert playable.name == "playback.mp4"
    assert probe_media_codecs(playable) == ("h264", "aac")
