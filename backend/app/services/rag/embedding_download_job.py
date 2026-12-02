"""嵌入模型下载后台任务（进程内单任务）。

复用 rebuild_job 的线程状态机模式：桌面端单进程部署，后台线程 + 内存状态即可。
依赖缺失时自动用当前解释器 pip 安装，不需要用户手动配置环境；
下载走 huggingface_hub.snapshot_download，通过 HF_ENDPOINT 镜像绕过直连不可达；
模型落库后再触发索引重建，避免「配置切换但索引仍是旧向量」的静默劣化。
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from ...config import Settings, get_settings

_lock = threading.Lock()
_state: dict = {
    "status": "idle",
    "progress": 0.0,
    "message": "",
    "model": "",
    "started_at": None,
    "finished_at": None,
}
_thread: threading.Thread | None = None
# 当前阶段允许心跳推进到的进度上限：装依赖 0→0.1，下载 0.1→0.8，之后由主线程接管。
_phase_cap = 0.1

# 国内可达的 HuggingFace 镜像；用户可通过环境变量覆盖。
_DEFAULT_MIRROR = "https://hf-mirror.com"
# pip 源同样可覆盖；官方源在部分网络下不通时用户可切到可用镜像。
_DEFAULT_PIP_INDEX = "https://pypi.org/simple"
_PIP_TIMEOUT_SECONDS = 1800

# 只取推理必需文件，跳过 git 元数据与其他框架权重。
_ALLOW_PATTERNS = [
    "config.json",
    "modules.json",
    "sentence_bert_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "special_tokens_map.json",
    "1_Pooling/*",
    "model.safetensors",
    "pytorch_model.bin",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def models_dir(settings: Settings) -> Path:
    return Path(settings.chroma_dir).parent / "embedding_models"


def _heartbeat(stop: threading.Event) -> None:
    """装依赖/下载库不暴露细粒度回调，用心跳推进进度条给出可视反馈。"""
    while not stop.wait(1.0):
        with _lock:
            if _state["status"] == "running" and _state["progress"] < _phase_cap:
                _state["progress"] = min(_phase_cap, _state["progress"] + 0.03)


def _missing_dependencies() -> list[str]:
    import importlib.util

    return [
        name
        for name in ("sentence_transformers", "torch", "transformers")
        if importlib.util.find_spec(name) is None
    ]


def _dependency_ready() -> tuple[bool, str]:
    """保留原签名供状态检查；缺失依赖改为自动安装，不再提示手动 pip。"""
    missing = _missing_dependencies()
    if missing:
        return False, "缺少依赖：" + "、".join(missing) + "，将在下载任务中自动安装。"
    return True, ""


def _install_dependencies() -> None:
    """用当前解释器自动安装语义嵌入所需依赖，避免让用户手动配置环境。"""
    index = os.environ.get("PIP_INDEX_URL") or _DEFAULT_PIP_INDEX
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--index-url",
        index,
        "sentence-transformers==3.3.1",
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=_PIP_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip()[-500:]
        raise RuntimeError(f"自动安装依赖失败（pip 退出码 {result.returncode}）：{tail}")

    # 安装到当前解释器后刷新模块索引，再确认三个包都能被发现。
    import importlib

    importlib.invalidate_caches()
    still_missing = _missing_dependencies()
    if still_missing:
        raise RuntimeError("依赖安装后仍不可见：" + "、".join(still_missing))


def _run(model_name: str, settings: Settings) -> None:
    global _phase_cap
    stop = threading.Event()
    hb = threading.Thread(target=_heartbeat, args=(stop,), daemon=True)
    hb.start()
    try:
        missing = _missing_dependencies()
        if missing:
            with _lock:
                _state["message"] = "自动安装依赖：" + "、".join(missing)
            _install_dependencies()

        with _lock:
            _state["message"] = "下载模型权重"
            _state["progress"] = 0.1
        _phase_cap = 0.8

        from huggingface_hub import snapshot_download

        endpoint = os.environ.get("HF_ENDPOINT") or _DEFAULT_MIRROR
        os.environ["HF_ENDPOINT"] = endpoint
        target = models_dir(settings) / model_name.replace("/", "--")
        target.mkdir(parents=True, exist_ok=True)
        snapshot_download(
            repo_id=model_name,
            local_dir=str(target),
            allow_patterns=_ALLOW_PATTERNS,
            endpoint=endpoint,
        )

        with _lock:
            _state["message"] = "加载模型并重建索引"
            _state["progress"] = 0.9

        # 嵌入器会按配置中的逻辑模型名自动解析到本地下载目录，不再联网；
        # manifest 也记录逻辑名，与状态接口比较一致，不会误报索引不匹配。
        from . import indexer

        indexer.build_index(settings)

        with _lock:
            _state.update(status="succeeded", progress=1.0, message="模型下载完成，索引已重建")
    except Exception as exc:  # noqa: BLE001 - 失败原因需要反馈给用户
        with _lock:
            _state.update(
                status="failed",
                message=f"下载模型失败：{type(exc).__name__}: {exc}",
            )
    finally:
        stop.set()
        hb.join(timeout=2)
        _phase_cap = 0.1
        with _lock:
            _state["finished_at"] = _now()


def start(model_name: str, settings: Settings | None = None) -> dict:
    """启动下载；已在运行时直接返回当前状态。"""
    global _thread
    settings = settings or get_settings()
    with _lock:
        if _state["status"] == "running":
            return dict(_state)
        _phase_cap = 0.1
        _state.update(
            status="running",
            progress=0.0,
            message="准备下载模型",
            model=model_name,
            started_at=_now(),
            finished_at=None,
        )
        _thread = threading.Thread(target=_run, args=(model_name, settings), daemon=True)
        _thread.start()
        return dict(_state)


def get_state() -> dict:
    with _lock:
        return dict(_state)
