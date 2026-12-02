"""联网搜索：多配置管理、密钥掩码、会话开关与搜索接口解析。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.services import web_search as web_search_module
from app.services.web_search import search_web


def test_settings_have_no_preset_web_search_profile(isolated_env):
    with TestClient(app) as client:
        view = client.get("/api/settings/model").json()
        assert view["web_search_profiles"] == []
        assert view["active_web_search_profile_id"] == ""
        assert [p["key"] for p in view["web_search_presets"]] == ["custom", "deepseek"]
        presets = {p["key"]: p for p in view["web_search_presets"]}
        assert presets["deepseek"]["base_url"] == "https://api.deepseek.com/v1"
        assert presets["deepseek"]["default_count"] == 5


def test_create_switch_update_and_delete_search_profile(isolated_env):
    with TestClient(app) as client:
        missing_key = client.post(
            "/api/settings/web-search/profiles",
            json={"name": "DeepSeek", "provider_preset": "deepseek"},
        )
        assert missing_key.status_code == 400
        assert "密钥" in missing_key.json()["detail"]

        resp = client.post(
            "/api/settings/web-search/profiles",
            json={
                "name": "自定义搜索",
                "provider_preset": "custom",
                "web_search_base_url": "https://search.example.com/api",
                "web_search_count": 8,
                "web_search_timeout": 15,
                "activate": False,
            },
        )
        assert resp.status_code == 201, resp.text
        created = resp.json()
        assert created["api_key_configured"] is False
        # 第一份配置自动成为生效配置
        view = client.get("/api/settings/model").json()
        assert view["active_web_search_profile_id"] == created["id"]
        assert view["web_search_profiles"][0]["is_active"] is True

        edited = client.put(
            f"/api/settings/web-search/profiles/{created['id']}",
            json={"name": "自定义搜索 2", "web_search_api_key": "sk-web-search-123456"},
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["api_key_configured"] is True
        assert "sk-web-search-123456" not in client.get("/api/settings/model").text

        # 密钥留空表示不修改
        edited = client.put(
            f"/api/settings/web-search/profiles/{created['id']}",
            json={"web_search_api_key": "", "web_search_count": 6},
        )
        assert edited.json()["api_key_configured"] is True
        assert edited.json()["web_search_count"] == 6

        deleted = client.delete(f"/api/settings/web-search/profiles/{created['id']}")
        assert deleted.status_code == 200
        view = client.get("/api/settings/model").json()
        assert view["web_search_profiles"] == []
        assert view["active_web_search_profile_id"] == ""
        again = client.delete(f"/api/settings/web-search/profiles/{created['id']}")
        assert again.status_code == 404

        deepseek = client.post(
            "/api/settings/web-search/profiles",
            json={
                "name": "DeepSeek",
                "provider_preset": "deepseek",
                "web_search_api_key": "sk-deepseek-123456",
            },
        )
        assert deepseek.status_code == 201, deepseek.text
        assert deepseek.json()["web_search_base_url"] == "https://api.deepseek.com/v1"
        assert deepseek.json()["is_active"] is True


def test_session_web_search_toggle(isolated_env):
    with TestClient(app) as client:
        created = client.post(
            "/api/consultations",
            json={"title": "联网会话", "web_search_enabled": True},
        ).json()
        assert created["web_search_enabled"] is True
        detail = client.get(f"/api/consultations/{created['id']}").json()
        assert detail["web_search_enabled"] is True

        patched = client.patch(
            f"/api/consultations/{created['id']}",
            json={"web_search_enabled": False},
        )
        assert patched.status_code == 200
        assert patched.json()["web_search_enabled"] is False
        # 仅更新联网开关时不应重置知识库开关
        assert patched.json()["rag_enabled"] is True


def test_new_session_defaults_web_search_from_configuration(isolated_env):
    with TestClient(app) as client:
        # 未配置联网搜索时，不传开关应默认关闭。
        created = client.post("/api/consultations", json={"title": "无配置"}).json()
        assert created["web_search_enabled"] is False

        # 新增一份生效的 custom 配置后，不传开关应默认开启。
        profile = client.post(
            "/api/settings/web-search/profiles",
            json={
                "name": "自定义搜索",
                "provider_preset": "custom",
                "web_search_base_url": "https://search.example.com/api",
            },
        )
        assert profile.status_code == 201, profile.text
        created = client.post("/api/consultations", json={"title": "有配置"}).json()
        assert created["web_search_enabled"] is True

        # 显式关闭应始终尊重调用方，不被配置默认值覆盖。
        explicit = client.post(
            "/api/consultations",
            json={"title": "显式关闭", "web_search_enabled": False},
        ).json()
        assert explicit["web_search_enabled"] is False


def test_agent_tools_follow_session_flags():
    from app.services.consultation_agent import SEARCH_LAW_TOOL, WEB_SEARCH_TOOL, _build_tools

    unconfigured = Settings()
    assert _build_tools(True, True, unconfigured) == [SEARCH_LAW_TOOL]
    assert _build_tools(False, True, unconfigured) is None

    settings = Settings(web_search_base_url="https://api.deepseek.com/v1")
    assert _build_tools(True, False, settings) == [SEARCH_LAW_TOOL]
    assert _build_tools(False, False, settings) is None
    assert _build_tools(True, True, settings) == [SEARCH_LAW_TOOL, WEB_SEARCH_TOOL]
    assert _build_tools(False, True, settings) == [WEB_SEARCH_TOOL]


class _FakeResponse:
    status_code = 200

    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FakeAsyncClient:
    captured: dict = {}

    def __init__(self, payload: dict, *args, **kwargs):
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def post(self, url, json=None, headers=None):
        type(self).captured = {"url": url, "json": json, "headers": headers or {}}
        return _FakeResponse(self._payload)


@pytest.mark.asyncio
async def test_search_web_normalizes_results(monkeypatch):
    payload = {
        "data": [
            {
                "name": "民法典最新修订",
                "link": "https://example.com/law",
                "description": "示例摘要",
                "source": "示例站",
                "published_at": "2026-01-01",
            }
        ]
    }
    monkeypatch.setattr(
        web_search_module.httpx,
        "AsyncClient",
        lambda *args, **kwargs: _FakeAsyncClient(payload),
    )
    settings = Settings(
        web_search_base_url="https://api.example.com/v1/",
        web_search_api_key="sk-test",
        web_search_count=3,
    )

    results = await search_web("民法典", settings=settings, count=3)

    captured = _FakeAsyncClient.captured
    assert captured["url"] == "https://api.example.com/v1/tools/search"
    assert captured["json"] == {"query": "民法典", "count": 3, "need_content": True}
    assert captured["headers"]["Authorization"] == "Bearer sk-test"
    assert results == [
        {
            "title": "民法典最新修订",
            "url": "https://example.com/law",
            "snippet": "示例摘要",
            "content": "",
            "site_name": "示例站",
            "date": "2026-01-01",
        }
    ]
