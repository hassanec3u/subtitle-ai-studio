from __future__ import annotations

from fastapi.testclient import TestClient


def test_search_and_replace_subtitles_endpoint(client: TestClient) -> None:
    srt_bytes = (
        "1\n00:00:01,000 --> 00:00:03,000\nHello Doctor Smith.\n\n"
        "2\n00:00:04,000 --> 00:00:06,000\nDoctor Smith is here.\n"
    ).encode("utf-8")

    imp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("dialog.srt", srt_bytes, "application/x-subrip")},
        data={"name": "Replace Test", "ai_provider": "gemini"},
    )
    assert imp.status_code == 201
    pid = imp.json()["project"]["id"]

    cues = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[0]['id']}",
        json={"translated_text": "Bonjour Docteur Smith."},
    )
    client.patch(
        f"/api/v1/projects/{pid}/subtitles/{cues[1]['id']}",
        json={"translated_text": "Le docteur Smith est arrivé."},
    )

    # Case-insensitive replace across French translations
    rep = client.post(
        f"/api/v1/projects/{pid}/subtitles/replace",
        json={
            "find_text": "docteur",
            "replace_text": "Dr",
            "field": "translated_text",
            "case_sensitive": False,
        },
    )
    assert rep.status_code == 200
    assert rep.json()["updated_cues"] == 2
    assert rep.json()["total_replacements"] == 2

    after = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    assert after[0]["translated_text"] == "Bonjour Dr Smith."
    assert after[1]["translated_text"] == "Le Dr Smith est arrivé."

    # Invalid field rejected
    bad = client.post(
        f"/api/v1/projects/{pid}/subtitles/replace",
        json={"find_text": "Dr", "replace_text": "Pr", "field": "invalid"},
    )
    assert bad.status_code == 400

    client.delete(f"/api/v1/projects/{pid}")


def test_subtitle_create_delete_renumbering_and_job_history_delete(
    client: TestClient,
) -> None:
    srt_bytes = (
        "1\n00:00:01,000 --> 00:00:03,000\nFirst line.\n\n"
        "2\n00:00:07,000 --> 00:00:09,000\nThird line.\n"
    ).encode("utf-8")

    imp = client.post(
        "/api/v1/projects/import-srt",
        files={"file": ("crud.srt", srt_bytes, "application/x-subrip")},
        data={"name": "CRUD Test", "ai_provider": "gemini"},
    )
    assert imp.status_code == 201
    pid = imp.json()["project"]["id"]

    # Create a cue chronologically between cue 1 and cue 2 -> should become #2!
    created = client.post(
        f"/api/v1/projects/{pid}/subtitles",
        json={
            "start_timecode": "00:00:04,000",
            "end_timecode": "00:00:06,000",
            "original_text": "Second line inserted.",
            "translated_text": "Deuxième ligne insérée.",
        },
    )
    assert created.status_code == 201, created.text
    created_cue = created.json()
    assert created_cue["sequence_number"] == 2
    assert created_cue["translated_text"] == "Deuxième ligne insérée."

    items = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    assert [i["sequence_number"] for i in items] == [1, 2, 3]
    assert items[2]["original_text"] == "Third line."

    # Delete cue #2 -> remaining cues renumber back to [1, 2]
    del_cue = client.delete(f"/api/v1/projects/{pid}/subtitles/{created_cue['id']}")
    assert del_cue.status_code == 204

    items_after = client.get(f"/api/v1/projects/{pid}/subtitles").json()["items"]
    assert [i["sequence_number"] for i in items_after] == [1, 2]
    assert items_after[1]["original_text"] == "Third line."

    # Delete history job individually and clear finished jobs
    jobs = client.get("/api/v1/jobs", params={"project_id": pid}).json()
    assert len(jobs) == 1
    assert client.delete(f"/api/v1/jobs/{jobs[0]['id']}").status_code == 204
    assert client.get("/api/v1/jobs", params={"project_id": pid}).json() == []

    clear_resp = client.delete("/api/v1/jobs")
    assert clear_resp.status_code == 200
    assert "deleted_count" in clear_resp.json()

    assert client.delete(f"/api/v1/projects/{pid}").status_code == 204
