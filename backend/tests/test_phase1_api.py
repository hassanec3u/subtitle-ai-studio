from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.security import decrypt_secret, encrypt_secret, mask_api_key


def test_secret_encryption_roundtrip() -> None:
    raw = "sk-test-secret-value-123456"
    encrypted = encrypt_secret(raw)
    assert encrypted != raw
    assert raw not in encrypted
    assert decrypt_secret(encrypted) == raw
    assert mask_api_key(raw) == "sk-t••••••••3456"


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["phase"] == "production_ready"


def test_dashboard_empty_state(client: TestClient) -> None:
    response = client.get("/api/v1/dashboard/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["stats"]["total_projects"] == 0
    assert data["stats"]["translated_files"] == 0
    assert data["recent_projects"] == []


def test_project_crud_and_dashboard_reflection(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/projects",
        json={
            "name": "Documentaire Arte - Episode 01",
            "source_file": "episode_01_en.srt",
            "source_type": "srt",
            "source_language": "en",
            "target_language": "fr",
            "ai_provider": "gemini",
            "translation_style": "natural",
            "translation_register": "neutral",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    project_id = created["id"]
    assert created["status"] == "pending"
    assert created["ai_provider"] == "gemini"

    # Verify it shows up on dashboard
    dash_resp = client.get("/api/v1/dashboard/summary")
    assert dash_resp.status_code == 200
    assert dash_resp.json()["stats"]["total_projects"] == 1
    assert dash_resp.json()["stats"]["pending_projects"] == 1

    # Filter & search
    search_resp = client.get("/api/v1/projects", params={"search": "Arte"})
    assert search_resp.status_code == 200
    assert len(search_resp.json()) == 1

    # Update project
    patch_resp = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"name": "Documentaire Arte - Ep. 01 (FR)", "ai_provider": "anthropic"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Documentaire Arte - Ep. 01 (FR)"
    assert patch_resp.json()["ai_provider"] == "anthropic"

    # Delete project
    del_resp = client.delete(f"/api/v1/projects/{project_id}")
    assert del_resp.status_code == 204

    get_after_delete = client.get(f"/api/v1/projects/{project_id}")
    assert get_after_delete.status_code == 404


def test_providers_security_and_toggle(client: TestClient) -> None:
    list_resp = client.get("/api/v1/providers")
    assert list_resp.status_code == 200
    providers = list_resp.json()
    assert {p["provider_name"] for p in providers} == {"gemini", "openai", "anthropic"}

    # Cannot enable provider without API key
    bad_toggle = client.patch("/api/v1/providers/openai/toggle", json={"active": True})
    assert bad_toggle.status_code == 400

    # Save API key and verify raw key is NEVER returned
    secret_key = "sk-live-super-secret-key-9999"
    update_resp = client.put(
        "/api/v1/providers/openai",
        json={"api_key": secret_key, "selected_model": "gpt-4.1", "active": True},
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["has_api_key"] is True
    assert updated["active"] is True
    assert updated["selected_model"] == "gpt-4.1"
    assert updated["masked_api_key"] == "sk-l••••••••9999"
    assert secret_key not in update_resp.text

    # Clear API key disables provider
    clear_resp = client.put("/api/v1/providers/openai", json={"clear_api_key": True})
    assert clear_resp.status_code == 200
    assert clear_resp.json()["has_api_key"] is False
    assert clear_resp.json()["active"] is False

    # Test connection without key reports missing_key
    test_missing = client.post("/api/v1/providers/openai/test")
    assert test_missing.status_code == 200
    assert test_missing.json()["status"] == "missing_key"


def test_settings_read_update_and_reset_prompt(client: TestClient) -> None:
    get_resp = client.get("/api/v1/settings")
    assert get_resp.status_code == 200
    initial = get_resp.json()
    assert initial["default_source_language"] == "en"
    assert initial["default_target_language"] == "fr"
    assert "traducteur professionnel" in initial["system_prompt"]

    put_resp = client.put(
        "/api/v1/settings",
        json={
            "default_ai_provider": "anthropic",
            "default_translation_style": "cinematic",
            "default_translation_register": "casual",
            "max_chars_per_line": 44,
            "batch_size": 25,
            "system_prompt": "Prompt personnalisé suffisamment long pour passer la validation Pydantic.",
        },
    )
    assert put_resp.status_code == 200
    updated = put_resp.json()
    assert updated["default_ai_provider"] == "anthropic"
    assert updated["default_translation_style"] == "cinematic"
    assert updated["max_chars_per_line"] == 44

    reset_resp = client.post("/api/v1/settings/reset-prompt")
    assert reset_resp.status_code == 200
    assert "traducteur professionnel" in reset_resp.json()["system_prompt"]


def test_jobs_list_empty(client: TestClient) -> None:
    resp = client.get("/api/v1/jobs")
    assert resp.status_code == 200
    assert resp.json() == []
