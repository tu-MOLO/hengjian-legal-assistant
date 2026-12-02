"""知识库索引后台重建任务（进程内单任务）。

桌面端为单进程部署，用后台线程 + 内存状态即可，避免引入任务队列依赖。
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from ...config import Settings
from . import indexer

_lock = threading.Lock()
_state: dict = {
    "status": "idle",
    "progress": 0.0,
    "message": "",
    "started_at": None,
    "finished_at": None,
}
_thread: threading.Thread | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _on_progress(done: int, total: int) -> None:
    with _lock:
        _state["progress"] = 0.0 if total <= 0 else min(0.99, 0.05 + 0.9 * done / total)


def _run(settings: Settings) -> None:
    try:
        indexer.build_index(settings, progress_cb=_on_progress)
        with _lock:
            _state.update(status="succeeded", progress=1.0, message="索引重建完成")
    except Exception as exc:  # noqa: BLE001 - 失败原因需反馈给用户
        with _lock:
            _state.update(
                status="failed", message=f"重建索引失败：{type(exc).__name__}: {exc}"
            )
    finally:
        with _lock:
            _state["finished_at"] = _now()


def start(settings: Settings) -> dict:
    """启动重建；若已在运行则直接返回当前状态。"""
    global _thread
    with _lock:
        if _state["status"] == "running":
            return dict(_state)
        _state.update(
            status="running",
            progress=0.0,
            message="正在重建索引",
            started_at=_now(),
            finished_at=None,
        )
        _thread = threading.Thread(target=_run, args=(settings,), daemon=True)
        _thread.start()
        return dict(_state)


def get_state() -> dict:
    with _lock:
        return dict(_state)
