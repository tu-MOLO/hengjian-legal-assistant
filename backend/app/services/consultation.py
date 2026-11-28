"""法律咨询业务服务。

结构化回答：结论—分析—法律依据—处理建议—需要补充的信息—风险提示。
无可靠检索结果时明确提示未获得知识库支持，绝不编造法条。
"""
from __future__ import annotations

from typing import Any

from ..config import Settings, get_settings
from ..llm.base import LLMError
from ..llm.factory import create_llm_client
from ..schemas import Citation, ConsultationAnswer
from .contract_review import map_citations
from .prompts import CONSULTATION_SYSTEM
from .rag.retriever import RetrievalError, retrieve


class ConsultationError(Exception):
    def __init__(self, message: str, kind: str = "unknown"):
        self.message = message
        self.kind = kind
        super().__init__(message)


def _str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _build_prompt(question: str, history: list[dict], retrieved: list[Any], rag_enabled: bool) -> str:
    lines: list[str] = []
    if history:
        lines.append("【历史对话】")
        for msg in history[-6:]:
            role = "用户" if msg.get("role") == "user" else "助手"
            lines.append(f"{role}：{str(msg.get('content', ''))[:800]}")
        lines.append("")
    lines.append("【当前问题】")
    lines.append(question)
    lines.append("")
    if rag_enabled and retrieved:
        lines.append("【检索到的法律条文】（引用时请使用方括号内的编号填入 legal_basis_ids）")
        for i, a in enumerate(retrieved, start=1):
            division = f"（{a.division}）" if getattr(a, "division", "") else ""
            level = getattr(a, "level", "")
            version = getattr(a, "version", "")
            status = "现行有效" if getattr(a, "in_force", True) else "已失效"
            meta = "，".join(x for x in (level, version, status) if x)
            suffix = f"（{meta}）" if meta else ""
            lines.append(f"[{i}] 《{a.law_name}》{division}{a.article_no}{suffix}：{a.text[:600]}")
    else:
        lines.append("【检索到的法律条文】无（legal_basis_ids 必须为空数组 []，并说明未检索到可靠法律依据）")
    return "\n".join(lines)


def _compose_content(answer: ConsultationAnswer) -> str:
    parts = [
        f"### 结论\n{answer.conclusion}",
        f"### 分析\n{answer.analysis}",
    ]
    if answer.legal_basis:
        parts.append("### 法律依据")
        for c in answer.legal_basis:
            if c.status.value == "verified":
                parts.append(f"- 《{c.law_name}》{c.article_no}：{c.snippet}")
            else:
                parts.append("- 待人工核验（未检索到可靠法律依据）")
    if answer.recommendations:
        parts.append("### 处理建议")
        parts.extend(f"- {r}" for r in answer.recommendations)
    if answer.missing_info:
        parts.append("### 需要补充的信息")
        parts.extend(f"- {m}" for m in answer.missing_info)
    parts.append(f"### 风险提示\n{answer.risk_warning}")
    return "\n\n".join(parts)


async def run_consultation(
    *,
    question: str,
    history: list[dict],
    rag_enabled: bool,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()

    retrieved: list[Any] = []
    rag_message = ""
    if rag_enabled:
        try:
            retrieved = retrieve(question, top_k=settings.retrieval_top_k, settings=settings)
        except RetrievalError as exc:
            rag_message = f"法律知识库检索未成功：{exc.message}。本回答未获得知识库支持。"
        if rag_enabled and not retrieved and not rag_message:
            rag_message = "未检索到相关法律条文，本回答未获得知识库支持。"

    rag_used = bool(rag_enabled and retrieved)

    llm = create_llm_client(settings)
    payload = {
        "question": question,
        "retrieved": [
            {"law_name": a.law_name, "article_no": a.article_no, "text": a.text, "source_url": a.source_url}
            for a in retrieved
        ],
    }
    user_prompt = _build_prompt(question, history, retrieved, rag_enabled)

    try:
        result = await llm.generate_json(
            task="consultation",
            system=CONSULTATION_SYSTEM,
            user=user_prompt,
            payload=payload,
        )
    except LLMError as exc:
        raise ConsultationError(f"模型调用失败：{exc.message}", kind=exc.kind) from exc

    data = result.data if isinstance(result.data, dict) else {}
    citations = map_citations(data.get("legal_basis_ids"), retrieved)
    if not citations:
        citations = [Citation.pending("未检索到可靠法律依据，须结合现行有效法律人工核验。")]

    analysis = str(data.get("analysis") or "").strip()
    if not rag_used and rag_enabled:
        note = "（提示：本次回答未获得法律知识库支持，以上内容仅为模型一般性分析。）"
        if "知识库" not in analysis and "法律依据" not in analysis:
            analysis = f"{analysis}\n\n{note}" if analysis else note

    answer = ConsultationAnswer(
        conclusion=str(data.get("conclusion") or "").strip(),
        analysis=analysis,
        legal_basis=citations,
        recommendations=_str_list(data.get("recommendations")),
        missing_info=_str_list(data.get("missing_info")),
        risk_warning=str(data.get("risk_warning") or "本回答仅为辅助意见，须结合原始材料及现行有效法律人工复核。").strip(),
    )

    return {
        "answer": answer,
        "citations": citations,
        "rag_used": rag_used,
        "rag_message": rag_message,
        "model_name": result.model,
        "from_mock": result.from_mock,
        "content": _compose_content(answer),
    }