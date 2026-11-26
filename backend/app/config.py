"""后端配置管理。

密钥只从环境变量或本地运行期配置文件读取，绝不进入前端、版本库或日志。
模型配置与业务逻辑解耦：业务代码通过 ``get_settings()`` 读取合并后的配置，
更换模型地址/名称/密钥无需修改任何业务代码。
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
CONFIG_DIR = BACKEND_DIR / "config"
RUNTIME_SETTINGS_FILE = CONFIG_DIR / "runtime_settings.json"

# 可在运行时通过“模型设置”页面调整的字段白名单
RUNTIME_EDITABLE_KEYS = {
    "llm_provider",
    "llm_base_url",
    "llm_api_key",
    "llm_model",
    "llm_temperature",
    "llm_timeout",
    "embedding_provider",
    "embedding_model",
    "retrieval_top_k",
    "retrieval_score_threshold",
}


class Settings(BaseSettings):
    """从环境变量 / .env 读取的默认配置。"""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # 模型接入
    llm_provider: str = Field(default="mock", description="openai_compat | mock")
    llm_base_url: str = Field(default="https://api.openai.com/v1")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="gpt-4o-mini")
    llm_temperature: float = Field(default=0.2)
    llm_timeout: float = Field(default=60.0)

    # 嵌入与检索
    embedding_provider: str = Field(default="hash", description="hash | sentence_transformers")
    embedding_model: str = Field(default="BAAI/bge-small-zh-v1.5")
    embedding_dim: int = Field(default=512, description="本地 hash 嵌入维度")
    retrieval_top_k: int = Field(default=5)
    retrieval_score_threshold: float = Field(default=0.15)

    # 存储路径
    db_path: str = Field(default=str(DATA_DIR / "legal_assistant.db"))
    chroma_dir: str = Field(default=str(DATA_DIR / "chroma"))
    laws_data_dir: str = Field(default=str(BACKEND_DIR / "law_data"))
    law_index_manifest: str = Field(default=str(DATA_DIR / "law_index_manifest.json"))

    # 上传限制
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, description="10MB")
    max_text_length: int = Field(default=200_000)
    allowed_upload_exts: str = Field(default=".docx,.pdf,.txt")

    @property
    def allowed_ext_list(self) -> list[str]:
        return [e.strip().lower() for e in self.allowed_upload_exts.split(",") if e.strip()]


def _load_runtime_overrides() -> dict[str, Any]:
    """读取本地运行期配置覆盖项（若存在）。"""
    if not RUNTIME_SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(RUNTIME_SETTINGS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if k in RUNTIME_EDITABLE_KEYS}
    except (json.JSONDecodeError, OSError):
        return {}


@lru_cache(maxsize=1)
def _base_settings() -> Settings:
    return Settings()


def get_settings() -> Settings:
    """返回合并了运行期覆盖项的配置对象。

    每次调用都会重新读取运行期配置，保证“模型设置”页修改后立即生效。
    """
    base = _base_settings()
    overrides = _load_runtime_overrides()
    if not overrides:
        return base
    merged = base.model_dump()
    merged.update(overrides)
    return Settings(**merged)


def refresh_base_settings() -> None:
    """清除环境配置缓存，用于测试或热更新。"""
    _base_settings.cache_clear()


def save_runtime_settings(updates: dict[str, Any]) -> dict[str, Any]:
    """持久化运行期可编辑配置，返回实际写入的键值。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    current = _load_runtime_overrides()
    written: dict[str, Any] = {}
    for key, value in updates.items():
        if key in RUNTIME_EDITABLE_KEYS and value is not None:
            current[key] = value
            written[key] = value
    RUNTIME_SETTINGS_FILE.write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return written


def mask_secret(value: str) -> str:
    """掩码显示密钥，绝不返回明文。"""
    if not value:
        return ""
    if len(value) <= 6:
        return "*" * len(value)
    return value[:3] + "*" * (len(value) - 6) + value[-3:]


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    Path(get_settings().chroma_dir).mkdir(parents=True, exist_ok=True)