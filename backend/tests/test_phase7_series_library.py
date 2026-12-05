from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1 import library as library_api
from app.api.v1 import series as series_api
from app.core.config import get_settings
from app.models import Project, Series, SubtitleEntry
from app.services.subtitle.exporter import strip_sdh_text
from app.services.subtitle.storage import resolve_project_video_path
from app.services.translation.engine import _get_effective_bible

SAMPLE_SRT_SDH = """1
00:00:01,000 --> 00:00:03,000
(musique inquiétante)

2
00:00:04,000 --> 00:00:06,500
FRANKLIN : [soupire] On doit partir maintenant.

3
00:00:07,000 --> 00:00:09,000
<i>(sirènes au loin)</i>
- JEROME : D'accord, allons-y !

4
00:00:10,000 --> 00:00:12,000
♪ ♪
"""

SAMPLE_EP_SRT = """1
00:00:01,000 --> 00:00:03,000
Good morning, Franklin.

2
00:00:04,000 --> 00:00:06,000
Let's get to work.
"""


def test_strip_sdh_text_helper() -> None:
    assert strip_sdh_text("(rires)") == ""
    assert strip_sdh_text("<i>(musique inquiétante)</i>") == ""
    assert strip_sdh_text("♪ ♪") == ""
    assert strip_sdh_text("FRANKLIN : [soupire] On doit partir.") == "On doit partir."
    assert strip_sdh_text("- JEROME : D'accord !") == "- D'accord !"
    assert (
        strip_sdh_text("<i>(sirènes au loin)</i>\n- JEROME : Allons-y !")
        == "- Allons-y !"
    )


def test_export_strip_sdh_query_param(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/projects/import-srt",
        data={"name": "SDH Export Test", "source_language": "en", "target_language": "fr"},
        files={"file": ("sdh.srt", SAMPLE_SRT_SDH.encode("utf-8"), "application/x-subrip")},
    )
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["project"]["id"]

    # Without strip_sdh: all 4 cues exported
    check_raw = client.get(
        f"/api/v1/projects/{project_id}/export/check",
        params={"format": "srt", "track": "original", "strip_sdh": "false"},
    )
    assert check_raw.status_code == 200
    assert check_raw.json()["exported_cues"] == 4

    # With strip_sdh=true: only the 2 spoken dialogue cues remain, cleaned of speaker labels & brackets
    check_clean = client.get(
        f"/api/v1/projects/{project_id}/export/check",
        params={"format": "srt", "track": "original", "strip_sdh": "true"},
    )
    assert check_clean.status_code == 200
    assert check_clean.json()["exported_cues"] == 2

    download = client.get(
        f"/api/v1/projects/{project_id}/export",
        params={"format": "srt", "track": "original", "strip_sdh": "true"},
    )
    assert download.status_code == 200
    body = download.text
    assert "(musique inquiétante)" not in body
    assert "[soupire]" not in body
    assert "FRANKLIN :" not in body
    assert "JEROME :" not in body
    assert "On doit partir maintenant." in body
    assert "- D'accord, allons-y !" in body


def test_series_crud_multi_upload_navigation_and_shared_bible(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Create a Series with shared Bible
    create_resp = client.post(
        "/api/v1/series",
        json={
            "name": "Snowfall — Saison 1",
            "description": "Los Angeles, 1983.",
            "source_language": "en",
            "target_language": "fr",
            "translation_bible": "TON : Polar années 80.\nGLOSSAIRE : Avi -> Avi (vouvoiement).",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    series_id = create_resp.json()["id"]

    # 2. Multi-file upload of 3 SRT episodes out of order to test S01 E0x parsing & sorting
    files = [
        ("files", ("Snowfall - S01 E02 - Make Them Birds Fly.srt", SAMPLE_EP_SRT.encode("utf-8"), "text/plain")),
        ("files", ("Snowfall - S01 E01 - Pilot.srt", SAMPLE_EP_SRT.encode("utf-8"), "text/plain")),
        ("files", ("Snowfall - S01 E03 - Slow Hand.srt", SAMPLE_EP_SRT.encode("utf-8"), "text/plain")),
    ]
    upload_resp = client.post(f"/api/v1/series/{series_id}/episodes/upload", files=files)
    assert upload_resp.status_code == 200, upload_resp.text
    payload = upload_resp.json()
    assert payload["imported_count"] == 3
    episodes = payload["series"]["episodes"]
    assert [ep["episode_number"] for ep in episodes] == [1, 2, 3]

    # 3. Verify prev/next episode links on ProjectRead (for "Épisode suivant ▶" button)
    ep1 = client.get(f"/api/v1/projects/{episodes[0]['id']}").json()
    ep2 = client.get(f"/api/v1/projects/{episodes[1]['id']}").json()
    ep3 = client.get(f"/api/v1/projects/{episodes[2]['id']}").json()
    assert ep1["prev_episode_id"] is None
    assert ep1["next_episode_id"] == episodes[1]["id"]
    assert ep2["prev_episode_id"] == episodes[0]["id"]
    assert ep2["next_episode_id"] == episodes[2]["id"]
    assert ep3["prev_episode_id"] == episodes[1]["id"]
    assert ep3["next_episode_id"] is None

    # 4. Verify shared Series Bible inheritance in translation engine
    ep2_model = db_session.query(Project).filter(Project.id == uuid.UUID(episodes[1]["id"])).first()
    assert ep2_model is not None
    assert "Polar années 80" in _get_effective_bible(db_session, ep2_model)

    # 5. Verify batch series translation queues jobs for selected or all episodes
    dispatched: list[str] = []

    def _fake_dispatch(*args, **kwargs) -> str:
        dispatched.append(str(args[0]) if args else str(kwargs.get("job_id", "")))
        return "fake-task-id"

    monkeypatch.setattr(series_api, "dispatch_translation_task", _fake_dispatch)
    # Activate openai provider with a valid encrypted key so batch translate passes API key check
    from app.core.security import encrypt_secret
    from app.models import AIProvider

    openai_p = db_session.query(AIProvider).filter(AIProvider.provider_name == "openai").first()
    assert openai_p is not None
    openai_p.active = True
    openai_p.encrypted_api_key = encrypt_secret("sk-test-dummy-key")
    db_session.commit()

    batch_resp = client.post(
        f"/api/v1/series/{series_id}/translate",
        json={"mode": "resume", "episode_ids": [episodes[0]["id"], episodes[1]["id"]]},
    )
    assert batch_resp.status_code == 200, batch_resp.text
    assert batch_resp.json()["queued_count"] == 2
    assert len(dispatched) == 2

    # 6. Deleting series keeps episodes standalone (SET NULL)
    del_resp = client.delete(f"/api/v1/series/{series_id}")
    assert del_resp.status_code == 204
    ep1_after = client.get(f"/api/v1/projects/{episodes[0]['id']}").json()
    assert ep1_after["series_id"] is None


def test_local_library_browse_create_folder_and_zero_copy_import(
    client: TestClient, db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lib_root = tmp_path / "Videos"
    season_dir = lib_root / "SNOWFALL - Complete Season 1 S01"
    season_dir.mkdir(parents=True)

    # Create 2 mock mp4 videos + 2 matching sibling SRT files
    ep1_mp4 = season_dir / "Snowfall - S01 E01 - Pilot.mp4"
    ep1_srt = season_dir / "Snowfall - S01 E01 - Pilot.srt"
    ep2_mp4 = season_dir / "Snowfall - S01 E02 - Make Them Birds Fly.mp4"
    ep2_srt = season_dir / "Snowfall - S01 E02 - Make Them Birds Fly.srt"
    ep1_mp4.write_bytes(b"fake-mp4-video-bytes-1")
    ep1_srt.write_text(SAMPLE_EP_SRT, encoding="utf-8")
    ep2_mp4.write_bytes(b"fake-mp4-video-bytes-2")
    ep2_srt.write_text(SAMPLE_EP_SRT, encoding="utf-8")

    # Patch media_library_root to point to tmp_path/Videos
    settings = get_settings()
    monkeypatch.setattr(settings, "media_library_root", lib_root)
    monkeypatch.setattr(settings, "media_library_host_path", r"C:\Users\Test\Videos")

    # 1. Browse root
    browse_root = client.get("/api/v1/library/browse")
    assert browse_root.status_code == 200, browse_root.text
    root_data = browse_root.json()
    assert root_data["available"] is True
    assert len(root_data["entries"]) == 1
    assert root_data["entries"][0]["video_count"] == 2
    assert root_data["entries"][0]["srt_count"] == 2

    # 2. Create a new folder directly in Videos
    mkdir_resp = client.post(
        "/api/v1/library/folders",
        json={"parent_path": "", "folder_name": "Mes Films"},
    )
    assert mkdir_resp.status_code == 201, mkdir_resp.text
    assert (lib_root / "Mes Films").is_dir()

    # 3. Zero-copy import whole season folder into a Series
    imp_resp = client.post(
        "/api/v1/library/import-folder",
        json={"folder_path": "SNOWFALL - Complete Season 1 S01"},
    )
    assert imp_resp.status_code == 200, imp_resp.text
    imp_data = imp_resp.json()
    assert imp_data["imported_count"] == 2
    assert imp_data["skipped_count"] == 0
    episodes = imp_data["series"]["episodes"]
    assert len(episodes) == 2
    assert all(ep["is_linked_library"] is True for ep in episodes)
    assert all(ep["subtitle_count"] == 2 for ep in episodes)

    # Verify video resolves directly to tmp_path/Videos/... without copying
    ep1_model = db_session.query(Project).filter(Project.id == uuid.UUID(episodes[0]["id"])).first()
    assert ep1_model is not None
    assert ep1_model.external_media_path is not None
    resolved = resolve_project_video_path(ep1_model)
    assert resolved == ep1_mp4.resolve()

    # 4. Re-importing same folder skips already-linked episodes
    imp_again = client.post(
        "/api/v1/library/import-folder",
        json={
            "folder_path": "SNOWFALL - Complete Season 1 S01",
            "series_id": imp_data["series"]["id"],
        },
    )
    assert imp_again.status_code == 200
    assert imp_again.json()["imported_count"] == 0
    assert imp_again.json()["skipped_count"] == 2

    # 5. Deleting a linked project NEVER deletes the user's original video file!
    del_ep = client.delete(f"/api/v1/projects/{episodes[0]['id']}")
    assert del_ep.status_code == 204
    assert ep1_mp4.exists(), "Deleting a linked project must never delete the user's real video file!"
