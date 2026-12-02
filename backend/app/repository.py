"""数据仓储层：合同审查与法律咨询记录的持久化读写。"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from .database import get_conn


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 合同审查记录
# ---------------------------------------------------------------------------
def insert_review(
    *,
    review_id: str,
    title: str,
    filename: str | None,
    source_type: str,
    contract_type: str,
    stance: str,
    custom_contract_type: str | None = None,
    status: str,
    raw_text: str,
    result: dict[str, Any] | None,
    rag_enabled: bool,
    error_message: str | None = None,
) -> str:
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO contract_reviews
            (id,title,filename,source_type,contract_type,custom_contract_type,stance,status,raw_text,result_json,rag_enabled,error_message,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                review_id,
                title,
                filename,
                source_type,
                contract_type,
                custom_contract_type,
                stance,
                status,
                raw_text,
                json.dumps(result, ensure_ascii=False) if result is not None else None,
                1 if rag_enabled else 0,
                error_message,
                ts,
                ts,
            ),
        )
    return review_id


def update_review(
    review_id: str,
    *,
    status: str,
    result: dict[str, Any] | None,
    error_message: str | None = None,
) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE contract_reviews SET status=?, result_json=?, error_message=?, updated_at=? WHERE id=?",
            (
                status,
                json.dumps(result, ensure_ascii=False) if result is not None else None,
                error_message,
                now_iso(),
                review_id,
            ),
        )


def get_review_row(review_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM contract_reviews WHERE id=?", (review_id,)).fetchone()
    return dict(row) if row else None


def save_workbench(review_id: str, payload: dict[str, Any]) -> None:
    """保存工作台契约（文档 + 变更状态）。不刷 updated_at，避免历史列表顺序跳动。"""
    with get_conn() as conn:
        conn.execute(
            "UPDATE contract_reviews SET workbench_json=? WHERE id=?",
            (json.dumps(payload, ensure_ascii=False), review_id),
        )


def get_workbench_json(review_id: str) -> str | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT workbench_json FROM contract_reviews WHERE id=?", (review_id,)
        ).fetchone()
    if not row:
        return None
    return row["workbench_json"]


def list_review_rows() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM contract_reviews ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_review(review_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM contract_reviews WHERE id=?", (review_id,))
        return cur.rowcount > 0


def clear_reviews() -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM contract_reviews")
        return cur.rowcount


# ---------------------------------------------------------------------------
# 法律咨询会话与消息
# ---------------------------------------------------------------------------
def create_session(title: str, rag_enabled: bool, web_search_enabled: bool = False) -> dict[str, Any]:
    sid = uuid.uuid4().hex
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO consultation_sessions
            (id,title,rag_enabled,web_search_enabled,created_at,updated_at)
            VALUES (?,?,?,?,?,?)
            """,
            (
                sid,
                title,
                1 if rag_enabled else 0,
                1 if web_search_enabled else 0,
                ts,
                ts,
            ),
        )
    return {
        "id": sid,
        "title": title,
        "rag_enabled": rag_enabled,
        "web_search_enabled": web_search_enabled,
        "created_at": ts,
        "updated_at": ts,
    }


def get_session_row(session_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM consultation_sessions WHERE id=?", (session_id,)
        ).fetchone()
    return dict(row) if row else None


def list_session_rows() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.*, (SELECT COUNT(*) FROM consultation_messages m WHERE m.session_id=s.id) AS message_count
            FROM consultation_sessions s ORDER BY s.updated_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def delete_session(session_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM consultation_sessions WHERE id=?", (session_id,))
        return cur.rowcount > 0


def clear_sessions() -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM consultation_sessions")
        return cur.rowcount


def set_session_rag(session_id: str, rag_enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE consultation_sessions SET rag_enabled=?, updated_at=? WHERE id=?",
            (1 if rag_enabled else 0, now_iso(), session_id),
        )


def set_session_web_search(session_id: str, web_search_enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE consultation_sessions SET web_search_enabled=?, updated_at=? WHERE id=?",
            (1 if web_search_enabled else 0, now_iso(), session_id),
        )


def rename_session(session_id: str, title: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE consultation_sessions SET title=?, updated_at=? WHERE id=?",
            (title, now_iso(), session_id),
        )


def touch_session(session_id: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE consultation_sessions SET updated_at=? WHERE id=?", (now_iso(), session_id)
        )


def add_message(
    *,
    session_id: str,
    role: str,
    content: str,
    structure: dict[str, Any] | None = None,
    citations: list[dict[str, Any]] | None = None,
    rag_used: bool = False,
    trace: list[dict[str, Any]] | None = None,
    model: str = "",
) -> dict[str, Any]:
    mid = uuid.uuid4().hex
    ts = now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO consultation_messages (id,session_id,role,content,structure_json,citations_json,rag_used,trace_json,model,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (
                mid,
                session_id,
                role,
                content,
                json.dumps(structure, ensure_ascii=False) if structure is not None else None,
                json.dumps(citations, ensure_ascii=False) if citations is not None else None,
                1 if rag_used else 0,
                json.dumps(trace, ensure_ascii=False) if trace is not None else None,
                model or None,
                ts,
            ),
        )
    return {"id": mid, "created_at": ts}


def get_messages(session_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM consultation_messages WHERE session_id=? ORDER BY created_at ASC, rowid ASC",
            (session_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_last_assistant_message(session_id: str) -> bool:
    """删除会话末尾的 assistant 消息，用于重新生成时替换旧回答。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, role FROM consultation_messages WHERE session_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if not row or row["role"] != "assistant":
            return False
        conn.execute("DELETE FROM consultation_messages WHERE id=?", (row["id"],))
    return True


def delete_last_turn(session_id: str) -> bool:
    """删除会话末尾的一轮问答（回答 + 提问），用于撤销用户消息。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, role FROM consultation_messages WHERE session_id=? ORDER BY created_at DESC, rowid DESC LIMIT 2",
            (session_id,),
        ).fetchall()
        if not rows:
            return False
        last = rows[0]
        if last["role"] == "assistant":
            ids = [last["id"]]
            if len(rows) > 1 and rows[1]["role"] == "user":
                ids.append(rows[1]["id"])
        elif last["role"] == "user":
            ids = [last["id"]]
        else:
            return False
        conn.executemany("DELETE FROM consultation_messages WHERE id=?", [(i,) for i in ids])
    return True