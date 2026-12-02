"""模型设置接口。密钥仅从后端配置读取并掩码，绝不回传明文。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..config import (
    RUNTIME_EDITABLE_KEYS,
    activate_model_profile,
    activate_web_search_profile,
    create_model_profile,
    create_web_search_profile,
    delete_model_profile,
    delete_web_search_profile,
    get_settings,
    list_model_profiles,
    list_web_search_profiles,
    mask_secret,
    provider_preset_view,
    save_runtime_settings,
    settings_for_profile,
    settings_for_web_search_profile,
    sync_active_profile,
    update_model_profile,
    update_web_search_profile,
    web_search_preset_view,
)
from ..llm.base import LLMError
from ..llm.factory import create_llm_client
from ..schemas import (
    ModelProfileCreate,
    ModelProfileUpdate,
    ModelProviderPreset,
    ModelProfileView,
    ModelSettingsUpdate,
    ModelSettingsView,
    ModelTestRequest,
    WebSearchProfileCreate,
    WebSearchProfileUpdate,
    WebSearchProfileView,
    WebSearchProviderPreset,
    WebSearchTestRequest,
)
from ..services.web_search import WebSearchError, search_web

router = APIRouter(prefix="/api/settings", tags=["模型设置"])


def _profile_view(item: dict, active_id: str) -> ModelProfileView:
    return ModelProfileView(
        id=item["id"],
        name=item["name"],
        provider_preset=item.get("provider_preset", "custom"),
        llm_provider=item["llm_provider"],
        llm_base_url=item["llm_base_url"],
        llm_model=item["llm_model"],
        llm_temperature=item["llm_temperature"],
        llm_timeout=item["llm_timeout"],
        api_key_configured=bool(item.get("llm_api_key")),
        api_key_masked=mask_secret(str(item.get("llm_api_key") or "")),
        is_active=item["id"] == active_id,
    )


def _web_search_profile_view(item: dict, active_id: str) -> WebSearchProfileView:
    return WebSearchProfileView(
        id=item["id"],
        name=item["name"],
        provider_preset=item.get("provider_preset", "custom"),
        web_search_base_url=item["web_search_base_url"],
        web_search_count=item["web_search_count"],
        web_search_timeout=item["web_search_timeout"],
        api_key_configured=bool(item.get("web_search_api_key")),
        api_key_masked=mask_secret(str(item.get("web_search_api_key") or "")),
        is_active=item["id"] == active_id,
    )


def _view() -> ModelSettingsView:
    s = get_settings()
    profiles, active_id = list_model_profiles()
    search_profiles, search_active_id = list_web_search_profiles()
    return ModelSettingsView(
        llm_provider=s.llm_provider,
        llm_base_url=s.llm_base_url,
        llm_model=s.llm_model,
        llm_temperature=s.llm_temperature,
        llm_timeout=s.llm_timeout,
        api_key_configured=bool(s.llm_api_key),
        api_key_masked=mask_secret(s.llm_api_key),
        embedding_provider=s.embedding_provider,
        embedding_model=s.embedding_model,
        retrieval_top_k=s.retrieval_top_k,
        retrieval_score_threshold=s.retrieval_score_threshold,
        profiles=[_profile_view(p, active_id) for p in profiles],
        active_profile_id=active_id,
        editable_fields=sorted(RUNTIME_EDITABLE_KEYS),
        provider_presets=[ModelProviderPreset(**p) for p in provider_preset_view()],
        web_search_profiles=[
            _web_search_profile_view(p, search_active_id) for p in search_profiles
        ],
        active_web_search_profile_id=search_active_id,
        web_search_presets=[WebSearchProviderPreset(**p) for p in web_search_preset_view()],
    )


@router.get("/model", response_model=ModelSettingsView)
def get_model_settings() -> ModelSettingsView:
    return _view()


@router.put("/model", response_model=ModelSettingsView)
def update_model_settings(req: ModelSettingsUpdate) -> ModelSettingsView:
    updates = req.model_dump(exclude_none=True)
    # 空密钥视为“不修改”，避免误清空
    if not updates.get("llm_api_key"):
        updates.pop("llm_api_key", None)
    save_runtime_settings(updates)
    sync_active_profile(updates)
    return _view()


@router.get("/models", response_model=list[ModelProfileView])
def list_profiles() -> list[ModelProfileView]:
    profiles, active_id = list_model_profiles()
    return [_profile_view(p, active_id) for p in profiles]


@router.post("/models", response_model=ModelProfileView, status_code=201)
def add_profile(req: ModelProfileCreate) -> ModelProfileView:
    payload = req.model_dump(exclude={"activate"}, exclude_none=True)
    try:
        created = create_model_profile(payload, activate=req.activate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _, active_id = list_model_profiles()
    return _profile_view(created, active_id)


@router.put("/models/{profile_id}", response_model=ModelProfileView)
def edit_profile(profile_id: str, req: ModelProfileUpdate) -> ModelProfileView:
    payload = req.model_dump(exclude_none=True)
    if "llm_api_key" in payload and not payload["llm_api_key"]:
        payload.pop("llm_api_key")  # 留空表示沿用原密钥
    try:
        updated = update_model_profile(profile_id, payload)
    except KeyError:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    _, active_id = list_model_profiles()
    return _profile_view(updated, active_id)


@router.delete("/models/{profile_id}")
def remove_profile(profile_id: str) -> dict:
    try:
        delete_model_profile(profile_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "message": "已删除模型配置"}


@router.post("/models/{profile_id}/activate", response_model=ModelProfileView)
def switch_profile(profile_id: str) -> ModelProfileView:
    try:
        activated = activate_model_profile(profile_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    return _profile_view(activated, profile_id)


# ---------------------------------------------------------------------------
# 联网搜索配置
# ---------------------------------------------------------------------------
@router.get("/web-search/profiles", response_model=list[WebSearchProfileView])
def list_search_profiles() -> list[WebSearchProfileView]:
    profiles, active_id = list_web_search_profiles()
    return [_web_search_profile_view(p, active_id) for p in profiles]


@router.post("/web-search/profiles", response_model=WebSearchProfileView, status_code=201)
def add_search_profile(req: WebSearchProfileCreate) -> WebSearchProfileView:
    payload = req.model_dump(exclude={"activate"}, exclude_none=True)
    try:
        created = create_web_search_profile(payload, activate=req.activate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _, active_id = list_web_search_profiles()
    return _web_search_profile_view(created, active_id)


@router.put("/web-search/profiles/{profile_id}", response_model=WebSearchProfileView)
def edit_search_profile(profile_id: str, req: WebSearchProfileUpdate) -> WebSearchProfileView:
    payload = req.model_dump(exclude_none=True)
    if "web_search_api_key" in payload and not payload["web_search_api_key"]:
        payload.pop("web_search_api_key")  # 留空表示沿用原密钥
    try:
        updated = update_web_search_profile(profile_id, payload)
    except KeyError:
        raise HTTPException(status_code=404, detail="联网搜索配置不存在")
    _, active_id = list_web_search_profiles()
    return _web_search_profile_view(updated, active_id)


@router.delete("/web-search/profiles/{profile_id}")
def remove_search_profile(profile_id: str) -> dict:
    try:
        delete_web_search_profile(profile_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="联网搜索配置不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "message": "已删除联网搜索配置"}


@router.post("/web-search/profiles/{profile_id}/activate", response_model=WebSearchProfileView)
def switch_search_profile(profile_id: str) -> WebSearchProfileView:
    try:
        activated = activate_web_search_profile(profile_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="联网搜索配置不存在")
    return _web_search_profile_view(activated, profile_id)


@router.post("/model/test")
async def test_model(req: ModelTestRequest | None = None) -> dict:
    try:
        settings = (
            settings_for_profile(req.profile_id)
            if req and req.profile_id
            else get_settings()
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    client = create_llm_client(settings)
    if not client.available():
        return {"ok": False, "message": "模型未就绪：请检查接口地址、模型名称与密钥是否已配置。"}
    if client.is_mock:
        return {"ok": True, "message": "当前为模拟模型，无需网络即可运行。"}
    try:
        await client.generate_json(
            task="connectivity",
            system='你是连通性测试助手。请仅输出 JSON：{"ok": true}',
            user='请输出 {"ok": true}',
            payload={},
        )
    except LLMError as exc:
        return {"ok": False, "message": f"连接测试失败：{exc.message}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连接测试失败：{type(exc).__name__}"}
    return {"ok": True, "message": "模型连接正常。"}


@router.post("/web-search/test")
async def test_web_search(req: WebSearchTestRequest | None = None) -> dict:
    """用一条示例查询验证联网搜索配置是否可用。"""
    try:
        settings = (
            settings_for_web_search_profile(req.profile_id)
            if req and req.profile_id
            else get_settings()
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="联网搜索配置不存在")
    if not settings.web_search_base_url.strip():
        return {"ok": False, "message": "请先填写联网搜索接口地址。"}
    query = (req.query if req else None) or "中华人民共和国民法典 最新修订"
    try:
        results = await search_web(query, settings=settings, count=min(3, settings.web_search_count))
    except WebSearchError as exc:
        return {"ok": False, "message": f"联网搜索测试失败：{exc.message}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"联网搜索测试失败：{type(exc).__name__}"}
    return {
        "ok": True,
        "message": f"联网搜索正常，返回 {len(results)} 条结果。",
        "sample": results[:3],
    }

