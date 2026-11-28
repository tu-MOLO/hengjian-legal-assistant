"""法律咨询 Agent 循环。

模型可调用唯一工具 search_law 检索现行有效法律条文，工具结果以 role=tool 消息回填；
循环产出 thinking / tool_call / tool_result / delta 事件供 SSE 推送，最终回答为自由 Markdown。
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator

from ..config import Settings, get_settings
from ..enums import BasisStatus

from ..llm.factory import create_llm_client
from ..schemas import Citation
from .prompts import CONSULTATION_AGENT_SYSTEM
from .rag.retriever import RetrievalError, retrieve

MAX_MODEL_ROUNDS = 4
MAX_TOOL_TOP_K = 8
_DIRECT_ANSWER_HINT = "请基于已获得信息直接给出最终回答，不要再调用工具。"

SEARCH_LAW_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_law",
        "description": "检索法律知识库，返回与查询相关的现行有效法律条文。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "law_name": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 8},
            },
            "required": ["query"],
        },
    },
}


def _parse_arguments(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _to_citation(article: Any) -> Citation:
    return Citation(
        law_name=article.law_name,
        division=getattr(article, "division", ""),
        article_no=article.article_no,
        snippet=article.text[:300],
        source_url=getattr(article, "source_url", ""),
        level=getattr(article, "level", ""),
        version=getattr(article, "version", ""),
        valid_to=getattr(article, "valid_to", ""),
        in_force=getattr(article, "in_force", True),
        score=getattr(article, "score", None),
        status=BasisStatus.VERIFIED,
    )


async def _search_law(
    arguments: dict[str, Any], settings: Settings
) -> tuple[dict[str, Any], list[Citation], bool, int]:
    """执行 search_law，返回 (回填模型的结果, 引用条文, 是否成功, 耗时毫秒)。"""
    started = time.perf_counter()
    query = str(arguments.get("query") or "").strip()[:200]
    if not query:
        return {"ok": False}, [], False, _elapsed_ms(started)

    try:
        top_k = int(arguments.get("top_k") or settings.retrieval_top_k)
    except (TypeError, ValueError):
        top_k = settings.retrieval_top_k
    top_k = max(1, min(MAX_TOOL_TOP_K, top_k))
    law_name = str(arguments.get("law_name") or "").strip() or None

    try:
        articles = await asyncio.to_thread(
            retrieve, query, top_k=top_k, law_name=law_name, settings=settings
        )
    except RetrievalError:
        return {"ok": False}, [], False, _elapsed_ms(started)

    citations = [_to_citation(a) for a in articles]
    payload = {
        "ok": True,
        "articles": [
            {
                "law_name": a.law_name,
                "article_no": a.article_no,
                "text": a.text,
                "source_url": getattr(a, "source_url", ""),
                "score": getattr(a, "score", 0.0),
                "in_force": getattr(a, "in_force", True),
            }
            for a in articles
        ],
    }
    return payload, citations, True, _elapsed_ms(started)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _result_summary(count: int, ok: bool) -> str:
    if not ok:
        return "检索未成功，未获得法律条文"
    return f"检索到 {count} 条相关条文"


async def run_consultation_agent(
    *,
    question: str,
    history: list[dict],
    rag_enabled: bool,
    settings: Settings | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """多轮 Agent 循环，产出 SSE 事件字典（thinking / tool_call / tool_result / delta）。"""
    settings = settings or get_settings()
    llm = create_llm_client(settings)
    tools = [SEARCH_LAW_TOOL] if rag_enabled else None
    payload = {"question": question}

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": CONSULTATION_AGENT_SYSTEM}
    ]
    for item in history[-6:]:
        role = item.get("role")
        if role in ("user", "assistant"):
            messages.append({"role": role, "content": str(item.get("content") or "")[:800]})
    messages.append({"role": "user", "content": question})

    for _ in range(MAX_MODEL_ROUNDS):
        content_parts: list[str] = []
        tool_calls: list[Any] = []
        async for event in llm.chat_stream(
            messages=messages,
            tools=tools,
            task="consultation",
            payload=payload,
        ):
            if event.kind == "thinking":
                if event.text:
                    yield {"type": "thinking", "text": event.text}
            elif event.kind == "content":
                if event.text:
                    content_parts.append(event.text)
                    yield {"type": "delta", "text": event.text}
            elif event.kind == "done":
                tool_calls = list(event.tool_calls or [])

        if not tool_calls:
            return

        messages.append(
            {
                "role": "assistant",
                "content": "".join(content_parts) or None,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": call.arguments},
                    }
                    for call in tool_calls
                ],
            }
        )

        for call in tool_calls:
            tool_name = call.name or "search_law"
            arguments = _parse_arguments(call.arguments)
            yield {
                "type": "tool_call",
                "tool_name": tool_name,
                "arguments": arguments,
                "call_id": call.id,
            }

            if tool_name != "search_law":
                result_payload, citations, ok, elapsed = {"ok": False}, [], False, 0
            else:
                result_payload, citations, ok, elapsed = await _search_law(arguments, settings)

            yield {
                "type": "tool_result",
                "tool_name": tool_name,
                "summary": _result_summary(len(citations), ok),
                "citations": citations,
                "ok": ok,
                "elapsed_ms": elapsed,
            }
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result_payload, ensure_ascii=False),
                }
            )

    messages.append({"role": "system", "content": _DIRECT_ANSWER_HINT})
    async for event in llm.chat_stream(
        messages=messages,
        tools=None,
        task="consultation",
        payload=payload,
    ):
        if event.kind == "thinking":
            if event.text:
                yield {"type": "thinking", "text": event.text}
        elif event.kind == "content":
            if event.text:
                yield {"type": "delta", "text": event.text}


__all__ = ["MAX_MODEL_ROUNDS", "SEARCH_LAW_TOOL", "run_consultation_agent"]