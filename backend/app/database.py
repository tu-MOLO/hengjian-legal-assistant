"""SQLite 持久化层。

使用原生 sqlite3，避免引入额外 ORM。保存合同审查与法律咨询记录，支持重新打开、删除、清空。
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS contract_reviews (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    filename       TEXT,
    source_type    TEXT NOT NULL,
    contract_type  TEXT NOT NULL,
    custom_contract_type TEXT,
    stance         TEXT NOT NULL,
    status         TEXT NOT NULL,
    raw_text       TEXT NOT NULL,
    result_json    TEXT,
    workbench_json TEXT,
    rag_enabled    INTEGER NOT NULL DEFAULT 1,
    error_message  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consultation_sessions (
    id                 TEXT PRIMARY KEY,
    title              TEXT NOT NULL,
    rag_enabled        INTEGER NOT NULL DEFAULT 1,
    web_search_enabled INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consultation_messages (
    id             TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    role           TEXT NOT NULL,
    content        TEXT NOT NULL,
    structure_json TEXT,
    citations_json TEXT,
    rag_used       INTEGER NOT NULL DEFAULT 0,
    trace_json     TEXT,
    model          TEXT,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES consultation_sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON consultation_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_reviews_created ON contract_reviews(created_at);
CREATE INDEX IF NOT EXISTS idx_sessions_updated ON consultation_sessions(updated_at);
"""

_initialized = False


def _db_path() -> Path:
    path = Path(get_settings().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_message_trace_column(conn: sqlite3.Connection) -> None:
    """为既有库补上 trace_json 列（幂等迁移）。"""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(consultation_messages)")}
    if "trace_json" not in columns:
        conn.execute("ALTER TABLE consultation_messages ADD COLUMN trace_json TEXT")


def _ensure_message_model_column(conn: sqlite3.Connection) -> None:
    """为既有库补上 model 列（幂等迁移）。旧消息没有模型标注。"""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(consultation_messages)")}
    if "model" not in columns:
        conn.execute("ALTER TABLE consultation_messages ADD COLUMN model TEXT")


def _ensure_review_workbench_column(conn: sqlite3.Connection) -> None:
    """为既有库补上 workbench_json 列（幂等迁移）。旧记录首次打开时现场适配生成。"""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(contract_reviews)")}
    if "workbench_json" not in columns:
        conn.execute("ALTER TABLE contract_reviews ADD COLUMN workbench_json TEXT")


def _ensure_session_web_search_column(conn: sqlite3.Connection) -> None:
    """为既有库补上 web_search_enabled 列（幂等迁移），旧会话默认关闭联网检索。"""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(consultation_sessions)")}
    if "web_search_enabled" not in columns:
        conn.execute(
            "ALTER TABLE consultation_sessions ADD COLUMN web_search_enabled INTEGER NOT NULL DEFAULT 0"
        )


def _ensure_custom_contract_type_column(conn: sqlite3.Connection) -> None:
    """为既有库补上自定义合同类型列（幂等迁移）。"""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(contract_reviews)")}
    if "custom_contract_type" not in columns:
        conn.execute("ALTER TABLE contract_reviews ADD COLUMN custom_contract_type TEXT")


def init_db(force: bool = False) -> None:
    """初始化数据库表结构（幂等）。"""
    global _initialized
    if _initialized and not force:
        return
    with sqlite3.connect(_db_path()) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.executescript(_SCHEMA)
        _ensure_message_trace_column(conn)
        _ensure_message_model_column(conn)
        _ensure_review_workbench_column(conn)
        _ensure_session_web_search_column(conn)
        _ensure_custom_contract_type_column(conn)
        conn.commit()
    _initialized = True


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """获取带行工厂与级联删除的连接上下文。"""
    init_db()
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()