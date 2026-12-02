"""后端配置管理。

密钥只从环境变量或本地运行期配置文件读取，绝不进入前端、版本库或日志。
模型配置与业务逻辑解耦：业务代码通过 ``get_settings()`` 读取合并后的配置，
更换模型地址/名称/密钥无需修改任何业务代码。
"""
from __future__ import annotations

import base64
import copy
import json
import os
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

# ---------------------------------------------------------------------------
# 本地密钥加密：Windows DPAPI，密文绑定当前用户，文件被拷走也无法解密。
# 非 Windows 环境下退化为明文存储（仅用于开发调试）。
# ---------------------------------------------------------------------------
_SECRET_KEYS = ("llm_api_key",)
_SECRET_PREFIX = "dpapi:"


def _dpapi_crypt(raw: bytes, protect: bool) -> bytes | None:
    """调用 Windows DPAPI 加/解密字节串；不可用或失败时返回 None。"""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Blob(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = _Blob()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN：不弹窗
        if protect:
            ok = crypt32.CryptProtectData(
                ctypes.byref(blob_in), "hengjian", None, None, None, flags,
                ctypes.byref(blob_out),
            )
        else:
            ok = crypt32.CryptUnprotectData(
                ctypes.byref(blob_in), None, None, None, None, flags,
                ctypes.byref(blob_out),
            )
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(blob_out.pbData)
    except Exception:  # pragma: no cover - 依赖 Windows 环境
        return None


@lru_cache(maxsize=1)
def _dpapi_available() -> bool:
    return _dpapi_crypt(b"probe", True) is not None


def _encrypt_secret(value: str) -> str:
    """明文密钥 → ``dpapi:`` 密文；无法加密时保持原样。"""
    if not value or value.startswith(_SECRET_PREFIX):
        return value
    protected = _dpapi_crypt(value.encode("utf-8"), protect=True)
    if protected is None:
        return value
    return _SECRET_PREFIX + base64.b64encode(protected).decode("ascii")


def _decrypt_secret(value: str) -> str:
    """``dpapi:`` 密文 → 明文；解密失败视为未配置，绝不把密文当密钥使用。"""
    if not isinstance(value, str) or not value.startswith(_SECRET_PREFIX):
        return value
    try:
        raw = base64.b64decode(value[len(_SECRET_PREFIX):])
    except Exception:
        return ""
    plain = _dpapi_crypt(raw, protect=False)
    return plain.decode("utf-8", "ignore") if plain is not None else ""


def _apply_to_secrets(data: dict[str, Any], transform: Callable[[str], str]) -> None:
    """对顶层与 model_profiles 中的密钥字段应用 transform。"""
    def apply(holder: dict[str, Any]) -> None:
        for key in _SECRET_KEYS:
            value = holder.get(key)
            if isinstance(value, str) and value:
                holder[key] = transform(value)

    apply(data)
    profiles = data.get("model_profiles")
    if isinstance(profiles, list):
        for profile in profiles:
            if isinstance(profile, dict):
                apply(profile)


def _has_plaintext_secret(data: dict[str, Any]) -> bool:
    """是否存在尚未加密的明文密钥。"""
    def plain(holder: dict[str, Any]) -> bool:
        return any(
            isinstance(holder.get(key), str)
            and holder[key]
            and not holder[key].startswith(_SECRET_PREFIX)
            for key in _SECRET_KEYS
        )

    if plain(data):
        return True
    profiles = data.get("model_profiles")
    return isinstance(profiles, list) and any(
        isinstance(profile, dict) and plain(profile) for profile in profiles
    )


# 可在运行时通过“模型设置”页面调整的字段白名单
RUNTIME_EDITABLE_KEYS = {
    "llm_provider",
    "llm_base_url",
    "llm_api_key",
    "llm_require_key",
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
    "provider_preset",
    "llm_provider",
    "llm_base_url",
    "llm_api_key",
    "llm_require_key",
    "llm_model",
    "llm_temperature",
    "llm_timeout",
)

# 常见模型提供方预设：只预置接口地址，模型名称由使用者填写；
# 模拟模型与本地 Ollama 不需要密钥。is_mock 决定底层走模拟客户端，其余走 OpenAI 兼容客户端。
MODEL_PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "mock": {
        "label": "模拟模型",
        "base_url": "",
        "require_key": False,
        "is_mock": True,
        "default_model": "模拟模型",
    },
    "zhipu": {
        "label": "智谱开放平台",
        "base_url": "https://open.bigmodel.cn/api/paas/v4/",
        "require_key": True,
        "is_mock": False,
        "default_model": "",
    },
    "kimi": {
        "label": "Kimi 中国版",
        "base_url": "https://api.moonshot.cn/v1",
        "require_key": True,
        "is_mock": False,
        "default_model": "",
    },
    "minimax": {
        "label": "MiniMax 中国版",
        "base_url": "https://api.minimaxi.com/v1",
        "require_key": True,
        "is_mock": False,
        "default_model": "",
    },
    "deepseek": {
        "label": "深度求索",
        "base_url": "https://api.deepseek.com/v1",
        "require_key": True,
        "is_mock": False,
        "default_model": "",
    },
    "ollama": {
        "label": "Ollama",
        "base_url": "http://localhost:11434/v1",
        "require_key": False,
        "is_mock": False,
        "default_model": "",
    },
    "custom": {
        "label": "自定义接口",
        "base_url": "",
        "require_key": True,
        "is_mock": False,
        "default_model": "",
    },
}


def provider_preset_view() -> list[dict[str, Any]]:
    """下发给前端的提供方预设列表，按界面展示顺序排列。"""
    order = ("deepseek", "zhipu", "kimi", "minimax", "ollama", "custom", "mock")
    return [
        {
            "key": key,
            "label": MODEL_PROVIDER_PRESETS[key]["label"],
            "base_url": MODEL_PROVIDER_PRESETS[key]["base_url"],
            "require_key": MODEL_PROVIDER_PRESETS[key]["require_key"],
            "is_mock": MODEL_PROVIDER_PRESETS[key]["is_mock"],
            "default_model": MODEL_PROVIDER_PRESETS[key]["default_model"],
        }
        for key in order
    ]


def infer_provider_preset(provider: str, base_url: str) -> str:
    """旧配置没有预设标识时，按客户端类型与接口地址反推。"""
    if provider == "mock":
        return "mock"
    url = (base_url or "").strip().rstrip("/")
    if url:
        for key, preset in MODEL_PROVIDER_PRESETS.items():
            if preset["base_url"] and preset["base_url"].rstrip("/") == url:
                return key
    return "custom"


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
    llm_require_key: bool = Field(default=True, description="该提供方是否需要 API 密钥")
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
    allowed_upload_exts: str = Field(
        default=".docx,.pdf,.txt,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp"
    )
    # 扫描件 OCR 的页数上限，避免超大扫描件长时间占用 CPU
    ocr_max_pages: int = Field(default=50)

    @property
    def allowed_ext_list(self) -> list[str]:
        return [e.strip().lower() for e in self.allowed_upload_exts.split(",") if e.strip()]


def _read_runtime_file() -> dict[str, Any]:
    """读取完整的本地运行期配置，包含模型配置列表等非覆盖项。

    磁盘上的密钥为 DPAPI 密文，读取后解密；旧版本遗留的明文密钥会就地加密回写。
    """
    if not RUNTIME_SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(RUNTIME_SETTINGS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}
    needs_migration = _has_plaintext_secret(data)
    _apply_to_secrets(data, _decrypt_secret)
    if needs_migration and _dpapi_available():
        try:
            _write_runtime_file(data)
        except OSError:
            pass
    return data


def _write_runtime_file(data: dict[str, Any]) -> None:
    """写入运行期配置，密钥字段一律以 DPAPI 密文落盘。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = copy.deepcopy(data)
    _apply_to_secrets(payload, _encrypt_secret)
    RUNTIME_SETTINGS_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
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
    # 旧运行期配置缺少免密钥标志时，按当前生效配置补齐，
    # 避免咨询与测试连接的判定不一致。
    if "llm_require_key" not in overrides:
        profiles, active_id = _ensure_profiles(_read_runtime_file())
        current = next((p for p in profiles if p["id"] == active_id), None)
        if current:
            merged["llm_require_key"] = bool(current.get("llm_require_key", True))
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
        elif key == "provider_preset" and value not in MODEL_PROVIDER_PRESETS:
            value = infer_provider_preset(str(raw.get("llm_provider") or ""), str(raw.get("llm_base_url") or ""))
        elif key == "llm_require_key":
            preset = MODEL_PROVIDER_PRESETS.get(str(profile.get("provider_preset") or ""))
            value = preset["require_key"] if preset else defaults.get("llm_require_key", True)
            value = bool(value)
        profile[key] = value if value is not None else ""
    # 模拟模型不连接任何接口，历史配置里残留的地址、密钥与模型名一并清掉，
    # 避免设置页出现“模拟模型 + OpenAI 配置”这类误导性组合。
    if profile["provider_preset"] == "mock" or profile["llm_provider"] == "mock":
        profile["provider_preset"] = "mock"
        profile["llm_provider"] = "mock"
        profile["llm_base_url"] = ""
        profile["llm_api_key"] = ""
        profile["llm_require_key"] = False
        profile["llm_model"] = MODEL_PROVIDER_PRESETS["mock"]["default_model"]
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
    """新增模型配置；需密钥的提供方必须显式填写，模拟模型与 Ollama 免填。"""
    preset_key = str(payload.get("provider_preset") or "custom")
    preset = MODEL_PROVIDER_PRESETS.get(preset_key)
    if preset is None:
        raise ValueError("未知的提供方预设")
    if preset["require_key"] and not str(payload.get("llm_api_key") or "").strip():
        raise ValueError("新增该提供方模型必须填写 API 密钥")

    data = _read_runtime_file()
    profiles, active = _ensure_profiles(data)
    current = next((p for p in profiles if p["id"] == active), {})
    raw = {**current, **{k: v for k, v in payload.items() if k in MODEL_PROFILE_KEYS or k == "name"}}
    raw["provider_preset"] = preset_key
    raw["llm_provider"] = "mock" if preset["is_mock"] else "openai_compat"
    raw["llm_base_url"] = preset["base_url"]
    raw["llm_require_key"] = preset["require_key"]
    raw["llm_api_key"] = str(payload.get("llm_api_key") or "").strip()
    if preset["is_mock"] and not str(raw.get("llm_model") or "").strip():
        raw["llm_model"] = preset["default_model"]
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
        preset_key = payload.get("provider_preset")
        if preset_key in MODEL_PROVIDER_PRESETS:
            preset = MODEL_PROVIDER_PRESETS[preset_key]
            target["llm_provider"] = "mock" if preset["is_mock"] else "openai_compat"
            target["llm_base_url"] = preset["base_url"]
            target["llm_require_key"] = preset["require_key"]
        new_preset = MODEL_PROVIDER_PRESETS.get(str(target.get("provider_preset") or ""))
        if new_preset and not new_preset["require_key"]:
            target["llm_api_key"] = ""  # 切到免密钥提供方时清掉旧密钥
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