"""合同审查业务服务。

流程：切分后的条款 -> 检索法律条文 -> 组装提示词 -> 调用模型 -> 后端校验与归一化。
法律依据只从实际检索结果映射，原文片段强制取自已提交材料，杜绝虚构。
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from ..config import Settings, get_settings
from ..enums import BasisStatus, ContractType, RiskLevel, RiskType, SourceType, Stance
from ..llm.base import LLMError
from ..llm.factory import create_llm_client
from ..llm.openai_compat import extract_json
from ..schemas import (
    Citation,
    ClauseSegment,
    ContractParseResult,
    MissingClause,
    RiskItem,
)
from .prompts import CONTRACT_REVIEW_SYSTEM
from .rag.retriever import RetrievalError, retrieve_many

_COMMON_LAW_IDS = [
    "company_law",
    "market_entity_regulation",
    "civil_procedure_law",
    "arbitration_law",
    "spc_arbitration",
    "e_signature_law",
]

_CONTRACT_LAW_SCOPE = {
    ContractType.SALES: [
        "civil_code",
        "spc_civil_general",
        "spc_civil_contract",
        "spc_sales",
        "spc_commercial_housing",
        "spc_guarantee",
        "product_quality_law",
        "consumer_protection_law",
        "consumer_regulation",
        "price_law",
        "contract_admin_measures",
        "sme_payment_regulation",
        "ecommerce_law",
    ],
    ContractType.LEASE: [
        "civil_code",
        "spc_civil_general",
        "spc_civil_contract",
        "spc_lease",
        "spc_guarantee",
        "contract_admin_measures",
        "sme_payment_regulation",
    ],
    ContractType.SERVICE: [
        "civil_code",
        "spc_civil_general",
        "spc_civil_contract",
        "spc_guarantee",
        "consumer_protection_law",
        "consumer_regulation",
        "contract_admin_measures",
        "sme_payment_regulation",
        "ecommerce_law",
    ],
    ContractType.LABOR: [
        "labor_contract_law",
        "labor_law",
        "social_insurance_law",
        "labor_contract_regulation",
        "work_injury_regulation",
        "spc_labor_1",
        "spc_labor_2",
        "labor_dispute_law",
    ],
}


def _law_scope(contract_type: ContractType) -> list[str]:
    core = _CONTRACT_LAW_SCOPE.get(contract_type, [])
    return list(dict.fromkeys(core + _COMMON_LAW_IDS))


_LEVEL_MAP = {
    "high": RiskLevel.HIGH,
    "高": RiskLevel.HIGH,
    "高风险": RiskLevel.HIGH,
    "medium": RiskLevel.MEDIUM,
    "中": RiskLevel.MEDIUM,
    "中风险": RiskLevel.MEDIUM,
    "low": RiskLevel.LOW,
    "低": RiskLevel.LOW,
    "低风险": RiskLevel.LOW,
    "info": RiskLevel.INFO,
    "提示": RiskLevel.INFO,
    "信息": RiskLevel.INFO,
}
_LEVEL_ORDER = {"high": 3, "medium": 2, "low": 1, "info": 0}


class ReviewError(Exception):
    def __init__(self, message: str, kind: str = "unknown"):
        self.message = message
        self.kind = kind
        super().__init__(message)


def normalize_level(value: Any) -> RiskLevel:
    if isinstance(value, RiskLevel):
        return value
    text = str(value or "").strip().lower()
    return _LEVEL_MAP.get(text, RiskLevel.INFO)


def map_citations(raw_ids: Any, pool: list[Any]) -> list[Citation]:
    """把模型给出的检索条目编号映射为真实法律依据；越界或空则返回空列表。"""
    citations: list[Citation] = []
    seen: set[str] = set()
    if not isinstance(raw_ids, list):
        return citations
    for raw in raw_ids:
        try:
            idx = int(raw)
        except (TypeError, ValueError):
            continue
        if not (1 <= idx <= len(pool)):
            continue
        art = pool[idx - 1]
        key = f"{art.law_name}|{art.article_no}|{art.text[:20]}"
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                law_name=art.law_name,
                division=getattr(art, "division", ""),
                article_no=art.article_no,
                snippet=art.text[:300],
                source_url=art.source_url,
                level=getattr(art, "level", ""),
                version=getattr(art, "version", ""),
                valid_to=getattr(art, "valid_to", ""),
                in_force=getattr(art, "in_force", True),
                score=art.score,
                status=BasisStatus.VERIFIED,
            )
        )
    return citations


def _real_original(text: str, clauses: list[ClauseSegment], clause_index: int | None) -> str:
    """确保原文片段来自真实合同文本；模型改写或虚构时回退为真实条款片段。"""
    text = (text or "").strip()
    if clause_index is not None:
        for c in clauses:
            if c.index == clause_index:
                if text and text in c.text:
                    return text
                return c.text[:160]
        return ""
    if text:
        for c in clauses:
            if text in c.text:
                return text
    return ""


def _normalize_risks(raw: Any, pool: list[Any], clauses: list[ClauseSegment]) -> list[RiskItem]:
    out: list[RiskItem] = []
    if not isinstance(raw, list):
        return out
    valid_indices = {c.index for c in clauses}
    for item in raw:
        if not isinstance(item, dict):
            continue
        ci = item.get("clause_index")
        try:
            ci = int(ci) if ci is not None else None
        except (TypeError, ValueError):
            ci = None
        if ci not in valid_indices:
            ci = None

        risk_type = RiskType.from_any(item.get("risk_type_code") or item.get("risk_type"))
        citations = map_citations(item.get("legal_basis_ids"), pool)
        if citations:
            basis_status = BasisStatus.VERIFIED
        else:
            citations = [Citation.pending()]
            basis_status = BasisStatus.PENDING

        out.append(
            RiskItem(
                id=uuid.uuid4().hex[:12],
                risk_level=normalize_level(item.get("risk_level")),
                risk_type=risk_type.label,
                clause_index=ci,
                clause_location=str(item.get("clause_location") or ""),
                original_text=_real_original(item.get("original_text", ""), clauses, ci),
                description=str(item.get("description") or ""),
                suggestion=str(item.get("suggestion") or ""),
                suggested_clause=str(item.get("suggested_clause") or ""),
                legal_basis=citations,
                basis_status=basis_status,
            )
        )
    return out


def _normalize_missing(raw: Any) -> list[MissingClause]:
    out: list[MissingClause] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        clause_type = str(item.get("clause_type") or "").strip()
        if not clause_type:
            continue
        out.append(
            MissingClause(
                clause_type=clause_type,
                importance=normalize_level(item.get("importance")),
                note=str(item.get("note") or ""),
            )
        )
    return out


def _compute_overall(model_level: Any, risks: list[RiskItem], missing: list[MissingClause]) -> RiskLevel:
    levels = [r.risk_level.value for r in risks] + [m.importance.value for m in missing] + ["info"]
    derived = max(levels, key=lambda x: _LEVEL_ORDER.get(x, 0))
    got = normalize_level(model_level) if model_level else None
    if got is None:
        return RiskLevel(derived)
    return got if _LEVEL_ORDER.get(got.value, 0) >= _LEVEL_ORDER.get(derived, 0) else RiskLevel(derived)


def _build_user_prompt(
    contract_type: ContractType,
    stance: Stance,
    clauses: list[ClauseSegment],
    pool: list[Any],
) -> str:
    lines = [
        f"合同类型：{contract_type.label}",
        f"审查立场：{stance.label}",
        "",
        "【合同条款】",
    ]
    for c in clauses:
        head = c.heading or f"第{c.index}段"
        lines.append(f"[条款{c.index}] {head}")
        lines.append(c.text[:1500])
    lines.append("")
    if pool:
        lines.append("【检索到的法律条文】（引用时请使用方括号内的编号填入 legal_basis_ids）")
        for i, a in enumerate(pool, start=1):
            lines.append(f"[{i}] {a.law_name} {a.article_no}：{a.text[:500]}")
    else:
        lines.append("【检索到的法律条文】无（legal_basis_ids 必须为空数组 []）")
    return "\n".join(lines)


async def run_contract_review(
    *,
    title: str,
    filename: str | None,
    source_type: SourceType,
    contract_type: ContractType,
    stance: Stance,
    parse_result: ContractParseResult,
    rag_enabled: bool,
    settings: Settings | None = None,
    emit: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    clauses = parse_result.clauses
    if not clauses:
        raise ReviewError("合同未能切分出有效条款，无法审查。", kind="invalid_response")

    async def notify(event: dict[str, Any]) -> None:
        if emit is not None:
            await emit(event)

    await notify(
        {"type": "phase", "phase": "retrieve", "status": "start", "title": "检索法律依据", "detail": ""}
    )

    pool: list[Any] = []
    rag_supported = False
    retrieval_message = ""
    if rag_enabled:
        try:
            pool = retrieve_many(
                [c.text for c in clauses][:20],
                top_k=settings.retrieval_top_k,
                law_ids=_law_scope(contract_type),
                settings=settings,
                max_total=12,
            )
            rag_supported = len(pool) > 0
            if not pool:
                retrieval_message = "知识库未检索到相关法律条文，法律依据将标记为待人工核验。"
        except RetrievalError as exc:
            retrieval_message = f"法律知识库检索未成功：{exc.message}。本结果未获得知识库支持。"
            rag_supported = False

    await notify(
        {
            "type": "retrieval",
            "rag_enabled": rag_enabled,
            "rag_supported": rag_supported,
            "message": retrieval_message,
            "articles": [
                {
                    "law_name": a.law_name,
                    "article_no": a.article_no,
                    "text": a.text[:500],
                    "score": a.score,
                    "division": getattr(a, "division", ""),
                    "level": getattr(a, "level", ""),
                    "in_force": getattr(a, "in_force", True),
                }
                for a in pool
            ],
        }
    )

    llm = create_llm_client(settings)
    payload = {
        "contract_type": contract_type.value,
        "stance": stance.value,
        "clauses": [{"index": c.index, "heading": c.heading, "text": c.text} for c in clauses],
        "retrieved": [
            {"law_name": a.law_name, "article_no": a.article_no, "text": a.text, "source_url": a.source_url}
            for a in pool
        ],
    }
    user_prompt = _build_user_prompt(contract_type, stance, clauses, pool)

    model_name = getattr(llm, "_model", "") or llm.display_name
    from_mock = llm.is_mock

    if emit is None:
        try:
            result = await llm.generate_json(
                task="contract_review",
                system=CONTRACT_REVIEW_SYSTEM,
                user=user_prompt,
                payload=payload,
            )
        except LLMError as exc:
            raise ReviewError(f"模型调用失败：{exc.message}", kind=exc.kind) from exc
        data = result.data if isinstance(result.data, dict) else {}
        model_name = result.model
        from_mock = result.from_mock
    else:
        await notify(
            {
                "type": "phase",
                "phase": "generate",
                "status": "start",
                "title": "生成审查意见",
                "detail": f"条款 {len(clauses)} 项",
            }
        )
        chunks: list[str] = []
        try:
            async for chunk in llm.generate_json_stream(
                task="contract_review",
                system=CONTRACT_REVIEW_SYSTEM,
                user=user_prompt,
                payload=payload,
            ):
                chunks.append(chunk)
                await notify({"type": "delta", "text": chunk})
            data = extract_json("".join(chunks))
        except LLMError as exc:
            raise ReviewError(f"模型调用失败：{exc.message}", kind=exc.kind) from exc
        await notify(
            {"type": "phase", "phase": "finalize", "status": "start", "title": "校验并整理结果", "detail": ""}
        )

    risks = _normalize_risks(data.get("risks"), pool, clauses)
    missing = _normalize_missing(data.get("missing_clauses"))
    overall = _compute_overall(data.get("overall_risk_level"), risks, missing)
    summary = str(data.get("overall_summary") or "").strip()

    await notify(
        {"type": "phase", "phase": "finalize", "status": "done", "title": "审查完成", "detail": ""}
    )

    return {
        "overall_summary": summary,
        "overall_risk_level": overall,
        "risks": risks,
        "missing_clauses": missing,
        "rag_supported": rag_supported,
        "rag_enabled": rag_enabled,
        "retrieval_message": retrieval_message,
        "model_name": model_name,
        "from_mock": from_mock,
    }