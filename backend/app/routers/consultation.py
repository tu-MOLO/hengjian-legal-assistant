"""法律咨询相关接口：会话管理、连续对话与流式 Agent 咨询。"""
from __future__ import annotations

import json
from typing import Any, AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import repository
from ..config import Settings, get_settings, web_search_configured
from ..enums import MessageRole
from ..schemas import (
    AskRequest,
    Citation,
    ConsultationAnswer,
    ConsultationMessage,
    ConsultationSessionDetail,
    ConsultationSessionSummary,
    CreateSessionRequest,
    TraceEvent,
    UpdateSessionRequest,
)
from ..services.consultation import ConsultationError, run_consultation
from ..services.consultation_agent import run_consultation_agent

router = APIRouter(prefix="/api/consultations", tags=["法律咨询"])

_DEFAULT_TITLE = "新会话"
_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _json_default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    raise TypeError(f"无法序列化的类型：{type(value)!r}")


def _sse(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False, default=_json_default)}\n\n"


def _parse_trace(raw: str | None) -> list[TraceEvent]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    trace: list[TraceEvent] = []
    for item in items:
        try:
            trace.append(TraceEvent.model_validate(item))
        except ValueError:
            continue
    return trace


def _trace_event_from_agent(event: dict[str, Any]) -> TraceEvent | None:
    kind = event.get("type")
    if kind == "thinking":
        return TraceEvent(type="thinking", title="思考", text=str(event.get("text") or ""))
    if kind == "tool_call":
        tool_name = str(event.get("tool_name") or "")
        arguments = event.get("arguments")
        return TraceEvent(
            type="tool_call",
            title=f"调用 {tool_name}".strip(),
            tool_name=tool_name,
            arguments=arguments if isinstance(arguments, dict) else {},
        )
    if kind == "tool_result":
        return TraceEvent(
            type="tool_result",
            title=str(event.get("summary") or ""),
            tool_name=str(event.get("tool_name") or ""),
            citations=list(event.get("citations") or []),
            sources=list(event.get("sources") or []),
            ok=bool(event.get("ok", True)),
            elapsed_ms=int(event.get("elapsed_ms") or 0),
        )
    return None


def _model_label(settings: Settings) -> str:
    """回答所用模型的展示名，用于消息下方的模型标注。"""
    if (settings.llm_provider or "").lower() == "mock":
        return "模拟模型"
    return settings.llm_model or ""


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
        trace=_parse_trace(row.get("trace_json")),
        model=str(row.get("model") or ""),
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
                web_search_enabled=bool(row.get("web_search_enabled")),
                message_count=int(row.get("message_count", 0)),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )
    return out


@router.post("", response_model=ConsultationSessionSummary)
def create_session(req: CreateSessionRequest) -> ConsultationSessionSummary:
    title = (req.title or "").strip() or _DEFAULT_TITLE
    web_search = (
        req.web_search_enabled
        if req.web_search_enabled is not None
        else web_search_configured()
    )
    row = repository.create_session(title, req.rag_enabled, web_search)
    return ConsultationSessionSummary(
        id=row["id"],
        title=row["title"],
        rag_enabled=row["rag_enabled"],
        web_search_enabled=row["web_search_enabled"],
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
        web_search_enabled=bool(row.get("web_search_enabled")),
        messages=messages,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.patch("/{session_id}", response_model=ConsultationSessionSummary)
def update_session(session_id: str, req: UpdateSessionRequest) -> ConsultationSessionSummary:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")
    if req.title:
        repository.rename_session(session_id, req.title.strip())
    if req.rag_enabled is not None:
        repository.set_session_rag(session_id, req.rag_enabled)
    if req.web_search_enabled is not None:
        repository.set_session_web_search(session_id, req.web_search_enabled)
    row = repository.get_session_row(session_id)
    assert row is not None
    count = len(repository.get_messages(session_id))
    return ConsultationSessionSummary(
        id=row["id"],
        title=row["title"],
        rag_enabled=bool(row["rag_enabled"]),
        web_search_enabled=bool(row.get("web_search_enabled")),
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


def _prepare_turn(session_id: str, req: AskRequest, row: dict) -> list[dict]:
    """整理本次提问的历史上下文；重新生成时不重复记录提问。"""
    history_rows = repository.get_messages(session_id)
    if req.regenerate:
        if history_rows and history_rows[-1]["role"] == "assistant":
            repository.delete_last_assistant_message(session_id)
            history_rows = history_rows[:-1]
        if (
            history_rows
            and history_rows[-1]["role"] == "user"
            and history_rows[-1]["content"].strip() == req.question.strip()
        ):
            history_rows = history_rows[:-1]
    else:
        repository.add_message(session_id=session_id, role="user", content=req.question)
        if not history_rows and (row["title"] == _DEFAULT_TITLE or not row["title"].strip()):
            repository.rename_session(session_id, req.question[:20])
    return [{"role": r["role"], "content": r["content"]} for r in history_rows]


@router.delete("/{session_id}/messages/last")
def undo_last_turn(session_id: str) -> dict:
    """撤销最后一轮问答，前端据此把问题回填到输入框。"""
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not repository.delete_last_turn(session_id):
        raise HTTPException(status_code=400, detail="没有可撤销的消息")
    repository.touch_session(session_id)
    return {"ok": True, "message": "已撤销最后一轮问答"}


@router.post("/{session_id}/messages", response_model=ConsultationMessage)
async def ask(session_id: str, req: AskRequest) -> ConsultationMessage:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")

    settings = get_settings()
    rag_enabled = req.rag_enabled if req.rag_enabled is not None else bool(row["rag_enabled"])
    if req.rag_enabled is not None and req.rag_enabled != bool(row["rag_enabled"]):
        repository.set_session_rag(session_id, req.rag_enabled)
    web_search_enabled = (
        req.web_search_enabled
        if req.web_search_enabled is not None
        else bool(row["web_search_enabled"])
    )
    if (
        req.web_search_enabled is not None
        and req.web_search_enabled != bool(row["web_search_enabled"])
    ):
        repository.set_session_web_search(session_id, req.web_search_enabled)

    history = _prepare_turn(session_id, req, row)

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
        model=_model_label(settings),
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
        model=_model_label(settings),
    )

async def _consultation_stream(
    *,
    session_id: str,
    question: str,
    history: list[dict],
    rag_enabled: bool,
    web_search_enabled: bool,
    settings: Settings,
    model_name: str = "",
) -> AsyncIterator[str]:
    """SSE 事件流：过程事件实时推送，结束时保存 assistant 消息并使 done 携完整消息。"""
    yield _sse(
        {
            "type": "start",
            "session_id": session_id,
            "rag_enabled": rag_enabled,
            "web_search_enabled": web_search_enabled,
        }
    )

    content_parts: list[str] = []
    trace: list[TraceEvent] = []
    citations: list[Citation] = []
    seen: set[str] = set()
    thinking_buffer = ""

    try:
        async for event in run_consultation_agent(
            question=question,
            history=history,
            rag_enabled=rag_enabled,
            web_search_enabled=web_search_enabled,
            settings=settings,
        ):
            kind = event.get("type")
            if kind == "delta":
                content_parts.append(str(event.get("text") or ""))
            elif kind == "thinking":
                thinking_buffer += str(event.get("text") or "")
            elif kind == "tool_result":
                for citation in event.get("citations") or []:
                    key = f"{citation.law_name}|{citation.article_no}"
                    if key not in seen:
                        seen.add(key)
                        citations.append(citation)
            if kind != "thinking":
                if thinking_buffer:
                    trace.append(TraceEvent(type="thinking", title="思考", text=thinking_buffer))
                    thinking_buffer = ""
                trace_event = _trace_event_from_agent(event)
                if trace_event is not None:
                    trace.append(trace_event)
            yield _sse(event)
        if thinking_buffer:
            trace.append(TraceEvent(type="thinking", title="思考", text=thinking_buffer))
    except Exception as exc:  # 取消（CancelledError）不属于 Exception，天然不保存消息
        message = getattr(exc, "message", None) or str(exc) or "咨询回答生成失败"
        yield _sse(
            {
                "type": "error",
                "message": message,
                "kind": getattr(exc, "kind", None) or "unknown",
            }
        )
        return

    content = "".join(content_parts)
    rag_used = bool(citations) and rag_enabled
    saved = repository.add_message(
        session_id=session_id,
        role="assistant",
        content=content,
        structure=None,
        citations=[c.model_dump(mode="json") for c in citations],
        rag_used=rag_used,
        trace=[t.model_dump(mode="json") for t in trace],
        model=model_name,
    )
    repository.touch_session(session_id)

    message = ConsultationMessage(
        id=saved["id"],
        role=MessageRole.ASSISTANT,
        content=content,
        structure=None,
        citations=citations,
        rag_used=rag_used,
        created_at=saved["created_at"],
        trace=trace,
        model=model_name,
    )
    yield _sse({"type": "done", "message": message.model_dump(mode="json")})


@router.post("/{session_id}/messages/stream")
async def ask_stream(session_id: str, req: AskRequest) -> StreamingResponse:
    row = repository.get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="会话不存在")

    settings = get_settings()
    rag_enabled = req.rag_enabled if req.rag_enabled is not None else bool(row["rag_enabled"])
    if req.rag_enabled is not None and req.rag_enabled != bool(row["rag_enabled"]):
        repository.set_session_rag(session_id, req.rag_enabled)
    web_search_enabled = (
        req.web_search_enabled
        if req.web_search_enabled is not None
        else bool(row["web_search_enabled"])
    )
    if (
        req.web_search_enabled is not None
        and req.web_search_enabled != bool(row["web_search_enabled"])
    ):
        repository.set_session_web_search(session_id, req.web_search_enabled)

    history = _prepare_turn(session_id, req, row)

    return StreamingResponse(
        _consultation_stream(
            session_id=session_id,
            question=req.question,
            history=history,
            rag_enabled=rag_enabled,
            web_search_enabled=web_search_enabled,
            settings=settings,
            model_name=_model_label(settings),
        ),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


__all__ = ["ask", "ask_stream", "router", "ConsultationError", "run_consultation"]