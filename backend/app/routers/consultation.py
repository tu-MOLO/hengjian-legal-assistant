"""法律咨询相关接口：会话管理与连续对话。"""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from .. import repository
from ..config import get_settings
from ..enums import MessageRole
from ..schemas import (
    AskRequest,
    Citation,
    ConsultationAnswer,
    ConsultationMessage,
    ConsultationSessionDetail,
    ConsultationSessionSummary,
    CreateSessionRequest,
)
from ..services.consultation import ConsultationError, run_consultation

router = APIRouter(prefix="/api/consultations", tags=["法律咨询"])

_DEFAULT_TITLE = "新会话"


def _message_schema(row: dict) -> ConsultationMessage:
    structure = None
    if row.get("structure_json"):
        try:
            structure = ConsultationAnswer.model_validate(json.loads(row["structure_json"]))
        except (json.JSONDecodeError, ValueError):
            structure = None
    citations: list[Citation] = []
    if row.get("citations_json"):
        try:
            citations = [Citation.model_validate(c) for c in json.loads(row["citations_json"])]
        except (json.JSONDecodeError, ValueError):
            citations = []
    return ConsultationMessage(
        id=row["id"],
        role=MessageRole(row["role"]),
        content=row["content"],
        structure=structure,
        citations=citations,
        rag_used=bool(row["rag_used"]),
        created_at=row["created_at"],
    )


@router.get("", response_model=list[ConsultationSessionSummary])
def list_sessions() -> list[ConsultationSessionSummary]:
    out: list[ConsultationSessionSummary] = []
    for row in repository.list_session_rows():
        out.append(
            ConsultationSessionSummary(
                id=row["id"],
                title=row["title"],
                rag_enabled=bool(row["rag_enabled"]),
                message_count=int(row.get("message_count", 0)),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )
    return out


@router.post("", response_model=ConsultationSessionSummary)
def create_session(req: CreateSessionRequest) -> ConsultationSessionSummary:
    title = (req.title or "").strip() or _DEFAULT_TITLE
    row = repository.create_session(title, req.rag_enabled)
    return ConsultationSessionSummary(
        id=row["id"],
        title=row["title"],
        rag_enabled=row["rag_enabled"],
        message_count=0,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("/{session_id}", response_model=ConsultationSessionDetail)
def get_session(session_id: str) -> ConsultationSessionDetail:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")
    messages = [_message_schema(m) for m in repository.get_messages(session_id)]
    return ConsultationSessionDetail(
        id=row["id"],
        title=row["title"],
        rag_enabled=bool(row["rag_enabled"]),
        messages=messages,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.patch("/{session_id}", response_model=ConsultationSessionSummary)
def update_session(session_id: str, req: CreateSessionRequest) -> ConsultationSessionSummary:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")
    if req.title:
        repository.rename_session(session_id, req.title.strip())
    repository.set_session_rag(session_id, req.rag_enabled)
    row = repository.get_session_row(session_id)
    assert row is not None
    count = len(repository.get_messages(session_id))
    return ConsultationSessionSummary(
        id=row["id"],
        title=row["title"],
        rag_enabled=bool(row["rag_enabled"]),
        message_count=count,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.delete("/{session_id}")
def delete_session(session_id: str) -> dict:
    if not repository.delete_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"ok": True, "message": "已删除会话"}


@router.delete("")
def clear_sessions() -> dict:
    n = repository.clear_sessions()
    return {"ok": True, "message": f"已清空 {n} 个会话"}


@router.post("/{session_id}/messages", response_model=ConsultationMessage)
async def ask(session_id: str, req: AskRequest) -> ConsultationMessage:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")

    settings = get_settings()
    rag_enabled = req.rag_enabled if req.rag_enabled is not None else bool(row["rag_enabled"])
    if req.rag_enabled is not None and req.rag_enabled != bool(row["rag_enabled"]):
        repository.set_session_rag(session_id, req.rag_enabled)

    history_rows = repository.get_messages(session_id)
    history = [{"role": r["role"], "content": r["content"]} for r in history_rows]

    repository.add_message(session_id=session_id, role="user", content=req.question)
    if not history and (row["title"] == _DEFAULT_TITLE or not row["title"].strip()):
        repository.rename_session(session_id, req.question[:20])

    try:
        result = await run_consultation(
            question=req.question,
            history=history,
            rag_enabled=rag_enabled,
            settings=settings,
        )
    except ConsultationError as exc:
        repository.touch_session(session_id)
        raise HTTPException(status_code=502, detail=f"咨询回答生成失败：{exc.message}") from exc

    answer: ConsultationAnswer = result["answer"]
    citations: list[Citation] = result["citations"]
    saved = repository.add_message(
        session_id=session_id,
        role="assistant",
        content=result["content"],
        structure=answer.model_dump(mode="json"),
        citations=[c.model_dump(mode="json") for c in citations],
        rag_used=result["rag_used"],
    )
    repository.touch_session(session_id)

    return ConsultationMessage(
        id=saved["id"],
        role=MessageRole.ASSISTANT,
        content=result["content"],
        structure=answer,
        citations=citations,
        rag_used=result["rag_used"],
        created_at=saved["created_at"],
    )