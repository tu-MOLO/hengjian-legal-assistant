"""模型设置接口。密钥仅从后端配置读取并掩码，绝不回传明文。"""
from __future__ import annotations

from fastapi import APIRouter

from ..config import (
    RUNTIME_EDITABLE_KEYS,
    get_settings,
    mask_secret,
    save_runtime_settings,
)
from ..llm.base import LLMError
from ..llm.factory import create_llm_client
from ..schemas import ModelSettingsUpdate, ModelSettingsView

router = APIRouter(prefix="/api/settings", tags=["模型设置"])


def _view() -> ModelSettingsView:
    s = get_settings()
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
        editable_fields=sorted(RUNTIME_EDITABLE_KEYS),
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
    return _view()


@router.post("/model/test")
async def test_model() -> dict:
    settings = get_settings()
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