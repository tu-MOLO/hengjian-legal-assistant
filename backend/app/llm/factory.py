"""模型客户端工厂。根据配置返回统一接口的实现，业务代码无需感知具体类型。"""
from __future__ import annotations

from ..config import Settings, get_settings
from .base import LLMClient
from .mock import MockLLMClient
from .openai_compat import OpenAICompatClient


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    """根据当前配置创建模型客户端。"""
    settings = settings or get_settings()
    provider = (settings.llm_provider or "mock").lower()
    if provider in ("openai", "openai_compat", "compat", "real"):
        return OpenAICompatClient(settings)
    return MockLLMClient(settings)