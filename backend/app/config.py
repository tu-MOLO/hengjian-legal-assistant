"""后端配置管理。

密钥只从环境变量或本地运行期配置文件读取，绝不进入前端、版本库或日志。
模型配置与业务逻辑解耦：业务代码通过 ``get_settings()`` 读取合并后的配置，
更换模型地址/名称/密钥无需修改任何业务代码。
"""
from __future__ import annotations

import json
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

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

# 一份模型配置所包含的字段；切换配置时整体替换运行期覆盖项中的这些键。
MODEL_PROFILE_KEYS = (
    "llm_provider",
    "llm_base_url",
    "llm_api_key",
    "llm_model",
    "llm_temperature",
    "llm_timeout",
)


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


def _read_runtime_file() -> dict[str, Any]:
    """读取完整的本地运行期配置，包含模型配置列表等非覆盖项。"""
    if not RUNTIME_SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(RUNTIME_SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _write_runtime_file(data: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    RUNTIME_SETTINGS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load_runtime_overrides() -> dict[str, Any]:
    """读取本地运行期配置覆盖项（若存在）。"""
    data = _read_runtime_file()
    return {k: v for k, v in data.items() if k in RUNTIME_EDITABLE_KEYS}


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
    current = _read_runtime_file()
    written: dict[str, Any] = {}
    for key, value in updates.items():
        if key in RUNTIME_EDITABLE_KEYS and value is not None:
            current[key] = value
            written[key] = value
    _write_runtime_file(current)
    return written


# ---------------------------------------------------------------------------
# 多模型配置
# ---------------------------------------------------------------------------
def _normalize_profile(raw: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any] | None:
    """规整单份模型配置，补齐缺失字段，杜绝历史数据缺项。"""
    if not isinstance(raw, dict):
        return None
    profile: dict[str, Any] = {
        "id": str(raw.get("id") or uuid.uuid4().hex[:12]),
        "name": str(raw.get("name") or "未命名模型")[:40],
    }
    for key in MODEL_PROFILE_KEYS:
        value = raw.get(key, defaults.get(key))
        if key == "llm_temperature":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(defaults.get("llm_temperature", 0.2))
        elif key == "llm_timeout":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(defaults.get("llm_timeout", 60.0))
        profile[key] = value if value is not None else ""
    return profile


def _ensure_profiles(data: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """读取模型配置列表；旧配置首次访问时迁移为一份配置。"""
    defaults = _base_settings().model_dump()
    profiles = [
        p
        for p in (
            _normalize_profile(raw, defaults)
            for raw in (data.get("model_profiles") or [])
            if isinstance(raw, dict)
        )
        if p is not None
    ]
    active = str(data.get("active_model_profile_id") or "")
    if not profiles:
        merged = {**defaults, **_load_runtime_overrides()}
        name = "模拟模型" if merged.get("llm_provider") == "mock" else str(merged.get("llm_model") or "默认模型")
        profiles = [_normalize_profile({"name": name, **{k: merged.get(k) for k in MODEL_PROFILE_KEYS}}, defaults)]
        active = ""
    if active not in {p["id"] for p in profiles}:
        active = profiles[0]["id"]
        data["model_profiles"] = profiles
        data["active_model_profile_id"] = active
        for key in MODEL_PROFILE_KEYS:
            data[key] = profiles[0][key]
        _write_runtime_file(data)
    return profiles, active


def list_model_profiles() -> tuple[list[dict[str, Any]], str]:
    """返回已保存的模型配置与当前生效配置 ID。"""
    return _ensure_profiles(_read_runtime_file())


def _mutate_profiles(mutator: Callable[[list[dict[str, Any]]], str | None]) -> None:
    """统一的模型配置写入口：改动后回写列表，并把生效配置同步为顶层覆盖项。"""
    data = _read_runtime_file()
    profiles, active = _ensure_profiles(data)
    new_active = mutator(profiles) or active
    data["model_profiles"] = profiles
    if new_active not in {p["id"] for p in profiles}:
        new_active = profiles[0]["id"]
    data["active_model_profile_id"] = new_active
    current = next((p for p in profiles if p["id"] == new_active), None)
    if current:
        for key in MODEL_PROFILE_KEYS:
            data[key] = current[key]
    _write_runtime_file(data)


def create_model_profile(payload: dict[str, Any], activate: bool = False) -> dict[str, Any]:
    """新增模型配置；密钥必须显式填写，编辑时留空才表示不修改。"""
    if not str(payload.get("llm_api_key") or "").strip():
        raise ValueError("新增模型必须填写 API 密钥")
    data = _read_runtime_file()
    profiles, active = _ensure_profiles(data)
    current = next((p for p in profiles if p["id"] == active), {})
    raw = {**current, **{k: v for k, v in payload.items() if k in MODEL_PROFILE_KEYS or k == "name"}}
    raw["llm_api_key"] = str(payload["llm_api_key"]).strip()
    raw["id"] = uuid.uuid4().hex[:12]
    created = _normalize_profile(raw, _base_settings().model_dump())
    assert created is not None

    def mutate(items: list[dict[str, Any]]) -> str | None:
        items.append(created)
        return created["id"] if activate else None

    _mutate_profiles(mutate)
    return created


def update_model_profile(profile_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """更新指定配置；密钥留空表示不修改。"""
    updated: dict[str, Any] = {}

    def mutate(items: list[dict[str, Any]]) -> None:
        target = next((p for p in items if p["id"] == profile_id), None)
        if target is None:
            raise KeyError(profile_id)
        for key, value in payload.items():
            if key in MODEL_PROFILE_KEYS and value is not None:
                target[key] = value
            elif key == "name" and value:
                target[key] = str(value)[:40]
        updated.update(target)

    _mutate_profiles(mutate)
    return updated


def delete_model_profile(profile_id: str) -> None:
    """删除配置；至少保留一份，避免模型接入处于无配置状态。"""
    def mutate(items: list[dict[str, Any]]) -> str | None:
        if len(items) <= 1:
            raise ValueError("至少保留一个模型配置")
        target = next((p for p in items if p["id"] == profile_id), None)
        if target is None:
            raise KeyError(profile_id)
        items.remove(target)
        return items[0]["id"]  # 删除生效配置时回退到第一份

    _mutate_profiles(mutate)


def activate_model_profile(profile_id: str) -> dict[str, Any]:
    """切换生效配置，返回切换后的配置。"""
    activated: dict[str, Any] = {}

    def mutate(items: list[dict[str, Any]]) -> str:
        target = next((p for p in items if p["id"] == profile_id), None)
        if target is None:
            raise KeyError(profile_id)
        activated.update(target)
        return profile_id

    _mutate_profiles(mutate)
    return activated


def sync_active_profile(updates: dict[str, Any]) -> None:
    """兼容旧的“模型设置”接口：把模型字段的修改同步回生效配置。"""
    keys = {k: v for k, v in updates.items() if k in MODEL_PROFILE_KEYS and v is not None}
    if not keys:
        return
    _, active_id = list_model_profiles()

    def mutate(items: list[dict[str, Any]]) -> None:
        for item in items:
            if item["id"] == active_id:
                item.update(keys)

    _mutate_profiles(mutate)


def settings_for_profile(profile_id: str) -> Settings:
    """按指定配置构造临时 Settings，用于“测试连接”而不切换生效配置。"""
    profiles, _ = list_model_profiles()
    target = next((p for p in profiles if p["id"] == profile_id), None)
    if target is None:
        raise KeyError(profile_id)
    merged = _base_settings().model_dump()
    merged.update({k: v for k, v in _read_runtime_file().items() if k in RUNTIME_EDITABLE_KEYS})
    for key in MODEL_PROFILE_KEYS:
        merged[key] = target[key]
    return Settings(**merged)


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