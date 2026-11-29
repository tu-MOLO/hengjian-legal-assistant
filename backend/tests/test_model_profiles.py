"""多模型配置：迁移、增删改查、切换与密钥掩码。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import settings_for_profile
from app.llm.factory import create_llm_client
from app.main import app


def test_legacy_config_migrates_to_one_profile(isolated_env):
    with TestClient(app) as client:
        view = client.get("/api/settings/model").json()
        assert len(view["profiles"]) == 1
        profile = view["profiles"][0]
        assert profile["is_active"] is True
        assert view["active_profile_id"] == profile["id"]
        assert "api_key_masked" in profile


def test_create_switch_update_and_delete(isolated_env):
    with TestClient(app) as client:
        before = client.get("/api/settings/model").json()
        resp = client.post(
            "/api/settings/models",
            json={
                "name": "备用模型",
                "llm_provider": "mock",
                "llm_model": "draft-x",
                "llm_base_url": "https://example.invalid/v1",
                "llm_api_key": "sk-test-key-001",
                "activate": False,
            },
        )
        assert resp.status_code == 201, resp.text
        created = resp.json()
        assert created["name"] == "备用模型"
        assert client.get("/api/settings/model").json()["active_profile_id"] == before["active_profile_id"]

        switched = client.post(f"/api/settings/models/{created['id']}/activate")
        assert switched.status_code == 200
        assert switched.json()["is_active"] is True
        current = client.get("/api/settings/model").json()
        assert current["llm_model"] == "draft-x"
        assert current["active_profile_id"] == created["id"]

        edited = client.put(
            f"/api/settings/models/{created['id']}",
            json={"name": "重命名的模型", "llm_model": "draft-y"},
        )
        assert edited.status_code == 200
        assert client.get("/api/settings/model").json()["llm_model"] == "draft-y"

        # 旧的单份设置接口仍可用，并同步回生效配置
        client.put("/api/settings/model", json={"llm_model": "via-legacy-api"})
        assert client.get("/api/settings/model").json()["profiles"][1]["llm_model"] == "via-legacy-api"

        deleted = client.delete(f"/api/settings/models/{created['id']}")
        assert deleted.status_code == 200
        current = client.get("/api/settings/model").json()
        assert len(current["profiles"]) == 1
        assert current["active_profile_id"] == current["profiles"][0]["id"]
        assert current["profiles"][0]["is_active"] is True

        last = client.delete(f"/api/settings/models/{current['profiles'][0]['id']}")
        assert last.status_code == 400


def test_create_requires_key_but_edit_can_keep_it(isolated_env):
    with TestClient(app) as client:
        missing = client.post(
            "/api/settings/models",
            json={"name": "无密钥模型", "llm_model": "missing-key"},
        )
        assert missing.status_code == 400
        assert "密钥" in missing.json()["detail"]

        created = client.post(
            "/api/settings/models",
            json={"name": "有密钥模型", "llm_model": "with-key", "llm_api_key": "sk-keep-123456"},
        ).json()
        before_mask = created["api_key_masked"]
        edited = client.put(
            f"/api/settings/models/{created['id']}",
            json={"llm_api_key": "", "llm_model": "with-key-2"},
        )
        assert edited.status_code == 200
        assert edited.json()["api_key_configured"] is True
        assert edited.json()["api_key_masked"] == before_mask
        assert "sk-keep-123456" not in client.get("/api/settings/models").text


def test_provider_presets_and_key_exemption(isolated_env):
    with TestClient(app) as client:
        view = client.get("/api/settings/model").json()
        presets = {p["key"]: p for p in view["provider_presets"]}
        assert {"mock", "zhipu", "kimi", "minimax", "deepseek", "ollama", "custom"} <= set(presets)
        assert [p["key"] for p in view["provider_presets"]] == [
            "deepseek", "zhipu", "kimi", "minimax", "ollama", "custom", "mock",
        ]
        assert presets["deepseek"]["base_url"] == "https://api.deepseek.com/v1"
        assert presets["mock"]["is_mock"] is True
        assert presets["mock"]["require_key"] is False
        assert presets["ollama"]["require_key"] is False

        # 模拟模型：无需密钥与地址，两个名称自动为“模拟模型”
        mock = client.post(
            "/api/settings/models",
            json={"name": "模拟模型", "provider_preset": "mock", "llm_model": "模拟模型"},
        )
        assert mock.status_code == 201, mock.text
        assert mock.json()["llm_provider"] == "mock"
        assert mock.json()["llm_base_url"] == ""
        assert mock.json()["api_key_configured"] is False

        # Ollama：免密钥，地址由预设带入
        ollama = client.post(
            "/api/settings/models",
            json={"name": "Ollama", "provider_preset": "ollama", "llm_model": "qwen2.5"},
        )
        assert ollama.status_code == 201, ollama.text
        assert ollama.json()["llm_base_url"] == "http://localhost:11434/v1"
        assert ollama.json()["api_key_configured"] is False
        ollama_client = create_llm_client(settings_for_profile(ollama.json()["id"]))
        assert ollama_client.available() is True

        # 需密钥的提供方仍然拒绝空密钥
        deepseek = client.post(
            "/api/settings/models",
            json={"name": "深度求索", "provider_preset": "deepseek", "llm_model": "deepseek-chat"},
        )
        assert deepseek.status_code == 400
        assert "密钥" in deepseek.json()["detail"]

        ok = client.post(
            "/api/settings/models",
            json={
                "name": "深度求索",
                "provider_preset": "deepseek",
                "llm_model": "deepseek-chat",
                "llm_api_key": "sk-test-123456",
            },
        )
        assert ok.status_code == 201, ok.text
        assert ok.json()["llm_base_url"] == "https://api.deepseek.com/v1"


def test_edit_preset_syncs_provider_and_clears_key(isolated_env):
    with TestClient(app) as client:
        created = client.post(
            "/api/settings/models",
            json={
                "name": "深度求索",
                "provider_preset": "deepseek",
                "llm_model": "deepseek-chat",
                "llm_api_key": "sk-switch-123456",
            },
        ).json()
        assert created["api_key_configured"] is True

        switched = client.put(
            f"/api/settings/models/{created['id']}",
            json={"provider_preset": "ollama", "llm_model": "qwen2.5"},
        )
        assert switched.status_code == 200
        data = switched.json()
        assert data["llm_base_url"] == "http://localhost:11434/v1"
        assert data["llm_provider"] == "openai_compat"
        assert data["api_key_configured"] is False

        to_mock = client.put(
            f"/api/settings/models/{created['id']}",
            json={"provider_preset": "mock", "llm_model": "模拟模型"},
        )
        assert to_mock.status_code == 200
        assert to_mock.json()["llm_provider"] == "mock"
        assert to_mock.json()["llm_base_url"] == ""


def test_reasoning_field_compatibility():
    from app.llm.openai_compat import _extract_reasoning

    assert _extract_reasoning({"reasoning_content": "甲"}) == "甲"
    assert _extract_reasoning({"reasoning": "乙"}) == "乙"
    assert _extract_reasoning({"thinking": "丙"}) == "丙"
    assert _extract_reasoning({"content": "正文"}) == ""


def test_legacy_profile_infers_preset(isolated_env):
    with TestClient(app) as client:
        view = client.get("/api/settings/model").json()
        assert view["profiles"][0]["provider_preset"] == "mock"


def test_api_key_masked_in_all_responses(isolated_env):
    with TestClient(app) as client:
        client.put("/api/settings/model", json={"llm_api_key": "sk-abcdefghijklmnop"})
        created = client.post(
            "/api/settings/models",
            json={"name": "带密钥的模型", "llm_api_key": "sk-zzzzzzzzzzzzzzzz"},
        ).json()
        assert created["api_key_configured"] is True
        for path in ("/api/settings/model", "/api/settings/models"):
            text = client.get(path).text
            assert "sk-abcdefghijklmnop" not in text
            assert "sk-zzzzzzzzzzzzzzzz" not in text


def test_test_endpoint_accepts_profile_id(isolated_env):
    with TestClient(app) as client:
        missing = client.post("/api/settings/model/test", json={"profile_id": "nope"})
        assert missing.status_code == 404
        profile = client.get("/api/settings/model").json()["profiles"][0]
        ok = client.post("/api/settings/model/test", json={"profile_id": profile["id"]})
        assert ok.status_code == 200
        assert ok.json()["ok"] is True
