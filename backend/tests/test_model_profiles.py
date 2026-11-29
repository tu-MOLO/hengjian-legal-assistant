"""多模型配置：迁移、增删改查、切换与密钥掩码。"""
from __future__ import annotations

from fastapi.testclient import TestClient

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
