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
            "ai_provider": "openai",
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


def test_playback_cache_prunes_over_5_files_and_over_48h_ttl(tmp_path: Path) -> None:
    import os
    import time

    from app.services.video import prune_playback_cache

    uploads = tmp_path / "uploads"
    now = time.time()

    # Create 7 cached playback.mp4 files:
    # - ep0 & ep1 are > 48h old (50h and 60h)
    # - ep2..ep6 are recent (1h..5h old) + ep7 is newest (10 min old) -> 6 recent total
    created: dict[str, Path] = {}
    ages_hours = {
        "ep0": 60,
        "ep1": 50,
        "ep2": 10,
        "ep3": 8,
        "ep4": 6,
        "ep5": 4,
        "ep6": 2,
        "ep7": 0.1,
    }
    for name, age_h in ages_hours.items():
        d = uploads / name
        d.mkdir(parents=True)
        cache = d / "playback.mp4"
        cache.write_bytes(b"cached-mp4")
        # Also create an original source file that must NEVER be deleted
        (d / "source.srt").write_text("keep-me", encoding="utf-8")
        ts = now - age_h * 3600
        os.utime(cache, (ts, ts))
        created[name] = cache

    deleted = prune_playback_cache(uploads, max_files=5, ttl_hours=48)
    # ep0, ep1 deleted by 48h TTL; ep2 deleted by max_files=5 cap -> 3 deleted total
    assert deleted == 3
    assert not created["ep0"].exists()
    assert not created["ep1"].exists()
    assert not created["ep2"].exists()
    for kept in ("ep3", "ep4", "ep5", "ep6", "ep7"):
        assert created[kept].exists()
    # Original non-cache files untouched everywhere
    for name in ages_hours:
        assert (uploads / name / "source.srt").exists()


def test_stream_episode_prewarms_next_episode_and_deduplicates(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.v1 import video as video_api
    from app.core.config import get_settings
    from app.services.video import schedule_playback_prewarm

    lib_root = tmp_path / "Videos"
    season_dir = lib_root / "Show S01"
    season_dir.mkdir(parents=True)

    ep1 = season_dir / "Show - S01 E01.mp4"
    ep2 = season_dir / "Show - S01 E02.mp4"
    ep1.write_bytes(b"fake-video-1")
    ep2.write_bytes(b"fake-video-2")

    settings = get_settings()
    monkeypatch.setattr(settings, "media_library_root", lib_root)

    imp = client.post(
        "/api/v1/library/import-folder",
        json={"folder_path": "Show S01"},
    )
    assert imp.status_code == 200, imp.text
    episodes = imp.json()["series"]["episodes"]
    assert len(episodes) == 2

    scheduled: list[tuple[Path, float]] = []

    def _capture_prewarm(
        video_path: Path | None,
        *,
        cache_dir: Path | None = None,
        delay_seconds: float = 0.0,
    ) -> bool:
        if video_path is not None:
            scheduled.append((video_path, delay_seconds))
        return True

    monkeypatch.setattr(video_api, "schedule_playback_prewarm", _capture_prewarm)
    monkeypatch.setattr(
        video_api,
        "ensure_browser_playable_media",
        lambda path, cache_dir=None: path,
    )

    resp = client.get(f"/api/v1/projects/{episodes[0]['id']}/media")
    assert resp.status_code == 200
    assert len(scheduled) == 1
    assert scheduled[0][0] == ep2.resolve()
    assert scheduled[0][1] == 4.0

    # Verify schedule_playback_prewarm returns False immediately when playback.mp4 already exists
    cached_dir = tmp_path / "already_cached"
    cached_dir.mkdir()
    (cached_dir / "playback.mp4").write_bytes(b"ready")
    assert schedule_playback_prewarm(ep2, cache_dir=cached_dir) is False


def test_large_or_10bit_uses_live_transcode_and_purges_tmp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.video import (
        MediaStreamInfo,
        build_live_stream_command,
        prune_playback_cache,
    )

    uploads = tmp_path / "uploads"
    proj_dir = uploads / "proj-odyssey"
    proj_dir.mkdir(parents=True)
    stale_tmp = proj_dir / "playback.10.tmp.mp4"
    stale_tmp.write_bytes(b"stale-13gb-partial")

    deleted = prune_playback_cache(uploads, purge_all_tmp=True)
    assert deleted == 1
    assert not stale_tmp.exists()

    uhd_info = MediaStreamInfo(
        video_codec="hevc",
        video_pix_fmt="yuv420p10le",
        audio_codec="dts",
        duration_ms=7200_000,
        file_size_bytes=30 * 1024 * 1024 * 1024,
        is_10bit=True,
        streaming_mode="live_transcode",
    )
    cmd = build_live_stream_command(Path("/media_library/odyssey.mkv"), uhd_info, start_seconds=125.5)
    assert "-ss" in cmd
    assert "125.500" in cmd
    assert "libx264" in cmd
    assert "aac" in cmd
    assert "frag_keyframe+empty_moov+default_base_moof" in cmd


def test_save_sibling_srt_beside_linked_library_video(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    lib_root = tmp_path / "Videos"
    lib_root.mkdir(parents=True)
    movie = lib_root / "The Odyssey 2026 UHD.mkv"
    orig_srt = lib_root / "The Odyssey 2026 UHD.srt"
    movie.write_bytes(b"fake-4k-mkv-bytes")
    orig_srt.write_text(
        "1\n00:00:01,000 --> 00:00:03,000\n(music) Hold the line!\n",
        encoding="utf-8",
    )

    settings = get_settings()
    monkeypatch.setattr(settings, "media_library_root", lib_root)
    monkeypatch.setattr(settings, "media_library_host_path", r"C:\Users\Test\Videos")

    imp = client.post(
        "/api/v1/library/import-files",
        json={"file_paths": ["The Odyssey 2026 UHD.mkv"]},
    )
    assert imp.status_code == 200, imp.text
    pid = imp.json()["projects"][0]["id"]

    # Translate cue 1
    cues = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[0]['id']}",
        json={"translated_text": "(musique) Tenez la ligne !"},
    )

    # Save sibling .fr.nosdh.srt directly beside the MKV
    save_resp = client.post(
        f"/api/v1/projects/{pid}/export/save-sibling-srt",
        json={
            "format": "srt",
            "track": "translated",
            "fallback_to_original": True,
            "strip_sdh": True,
        },
    )
    assert save_resp.status_code == 200, save_resp.text
    body = save_resp.json()
    assert body["filename"] == "The Odyssey 2026 UHD.fr.nosdh.srt"
    assert body["exported_cues"] == 1
    written = lib_root / body["filename"]
    assert written.exists()
    content = written.read_text(encoding="utf-8")
    assert "(musique)" not in content
    assert "Tenez la ligne !" in content
    # Original MKV completely untouched
    assert movie.read_bytes() == b"fake-4k-mkv-bytes"
