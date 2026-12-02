"""模拟模型（演示 / 测试用）。

无需真实密钥即可跑通审查与咨询主流程。明确标记为模拟模型，输出为演示性内容。
其“法律依据”只引用检索结果中的条目编号（legal_basis_ids），绝不自行编造法条名称或编号。
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from ..config import Settings
from .base import LLMClient, LLMEvent, LLMResult, ToolCall

# 各类合同通常应具备的条款及缺失判定（关键词）
_COMMON_MISSING = {
    "违约责任": (["违约责任", "违约金", "违约"], "high"),
    "争议解决": (["争议解决", "诉讼", "仲裁", "管辖"], "medium"),
    "合同解除": (["解除", "终止"], "medium"),
    "保密义务": (["保密", "商业秘密"], "low"),
}

_TYPE_MISSING = {
    "sales": {
        "交付与验收": (["验收", "交付", "交货"], "high"),
        "价款与支付": (["价款", "价格", "货款", "支付"], "high"),
        "质量保证": (["质量", "瑕疵", "保修"], "medium"),
    },
    "lease": {
        "租金与押金": (["租金", "押金", "保证金"], "high"),
        "租赁期限": (["租期", "租赁期限", "期限"], "medium"),
        "房屋维修": (["维修", "修缮"], "low"),
    },
    "service": {
        "服务内容与标准": (["服务内容", "服务标准", "服务范围"], "high"),
        "成果验收": (["验收", "成果"], "medium"),
        "费用与支付": (["费用", "报酬", "支付"], "high"),
    },
    "labor": {
        "劳动报酬": (["工资", "劳动报酬", "薪酬"], "high"),
        "工作时间与休息": (["工作时间", "休息", "考勤"], "medium"),
        "社会保险": (["社会保险", "社保", "五险"], "high"),
        "试用期": (["试用期"], "low"),
    },
    "construction": {
        "工程范围与工期": (["工期", "竣工", "工程范围"], "high"),
        "工程款支付": (["工程款", "进度款", "结算"], "high"),
        "质量保修": (["保修", "质量", "验收"], "medium"),
    },
    "technology": {
        "技术成果归属": (["成果归属", "知识产权", "权属"], "high"),
        "验收标准": (["验收", "技术指标", "标准"], "medium"),
        "技术保密": (["保密", "技术秘密"], "medium"),
    },
    "ip": {
        "权利归属": (["权属", "归属", "所有权"], "high"),
        "许可范围": (["许可", "授权", "使用范围"], "high"),
        "侵权责任": (["侵权", "赔偿", "维权"], "medium"),
    },
    "transport": {
        "运输期限": (["运输期限", "交付时间", "到货"], "high"),
        "货损责任": (["货损", "损坏", "丢失"], "high"),
        "运费与结算": (["运费", "费用", "结算"], "medium"),
    },
    "investment": {
        "投资金额与出资": (["出资", "投资金额", "认缴"], "high"),
        "收益分配": (["收益", "分红", "分配"], "high"),
        "退出机制": (["退出", "回购", "转让"], "medium"),
    },
    "guarantee": {
        "担保范围": (["担保范围", "保证范围", "主债权"], "high"),
        "保证期间": (["保证期间", "保证期限"], "high"),
        "担保物与登记": (["抵押", "质押", "登记"], "medium"),
    },
    "other": {
        "违约责任": (["违约", "赔偿", "违约金"], "high"),
        "争议解决": (["争议", "仲裁", "管辖"], "medium"),
    },
}


def _clip(text: str, n: int = 140) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= n else text[:n] + "…"


_MOCK_MODEL = "mock-legal-model"
_CONTENT_CHUNK = 36
_JSON_CHUNK = 48
_STREAM_DELAY = 0.008


def _last_user_content(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [p.get("text", "") for p in content if isinstance(p, dict)]
                return "".join(parts)
            return ""
    return ""


def _retrieved_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for message in reversed(messages):
        if message.get("role") != "tool":
            continue
        try:
            data = json.loads(message.get("content") or "{}")
        except (TypeError, ValueError):
            continue
        articles = data.get("articles") if isinstance(data, dict) else None
        if isinstance(articles, list):
            return [a for a in articles if isinstance(a, dict)]
    return []


class MockLLMClient(LLMClient):
    """规则驱动的模拟模型。"""

    display_name = "模拟模型（演示用）"
    is_mock = True

    def __init__(self, settings: Settings):
        self.settings = settings

    def available(self) -> bool:
        return True

    async def generate_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,
    ) -> LLMResult:
        payload = payload or {}
        if task == "contract_review":
            data = self._review(payload)
        elif task == "consultation":
            data = self._consult(payload)
        else:  # pragma: no cover - 兜底
            data = {"message": "模拟模型暂不支持该任务"}
        raw = json.dumps(data, ensure_ascii=False)
        return LLMResult(data=data, raw=raw, model="mock-legal-model", from_mock=True)

    # ------------------------------------------------------------------
    # 流式能力
    # ------------------------------------------------------------------
    async def chat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        task: str = "",
        payload: dict[str, Any] | None = None,
    ) -> AsyncIterator[LLMEvent]:
        payload = payload or {}
        has_tool_result = any(m.get("role") == "tool" for m in messages)

        if tools and not has_tool_result:
            yield LLMEvent(
                kind="thinking",
                text="先检索现行有效的法律条文，再据此组织回答。",
                model=_MOCK_MODEL,
                from_mock=True,
            )
            query = (
                payload.get("question")
                or _last_user_content(messages)
                or ""
            )
            arguments = json.dumps({"query": query, "top_k": 5}, ensure_ascii=False)
            yield LLMEvent(
                kind="done",
                tool_calls=[ToolCall(id="mock_call_1", name="search_law", arguments=arguments)],
                model=_MOCK_MODEL,
                from_mock=True,
            )
            return

        yield LLMEvent(
            kind="thinking",
            text="梳理问题要点，并核对已检索到的条文。",
            model=_MOCK_MODEL,
            from_mock=True,
        )
        yield LLMEvent(
            kind="thinking",
            text="按结论、依据与操作建议组织回答。",
            model=_MOCK_MODEL,
            from_mock=True,
        )

        question = payload.get("question") or _last_user_content(messages) or ""
        articles = payload.get("retrieved") or _retrieved_from_messages(messages)
        answer = self._consult_markdown(question, articles)
        for start in range(0, len(answer), _CONTENT_CHUNK):
            yield LLMEvent(
                kind="content",
                text=answer[start : start + _CONTENT_CHUNK],
                model=_MOCK_MODEL,
                from_mock=True,
            )
            await asyncio.sleep(_STREAM_DELAY)

        yield LLMEvent(kind="done", model=_MOCK_MODEL, from_mock=True)

    async def generate_json_stream(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        result = await self.generate_json(task=task, system=system, user=user, payload=payload)
        for start in range(0, len(result.raw), _JSON_CHUNK):
            yield result.raw[start : start + _JSON_CHUNK]
            await asyncio.sleep(_STREAM_DELAY)

    def _consult_markdown(self, question: str, articles: list[dict[str, Any]]) -> str:
        topic = _clip(question, 60) or "您提出的问题"
        parts = [
            f"## 关于“{topic}”的分析",
            "",
            "### 结论",
            "",
            "当前系统运行在【模拟模型】模式，以下为演示性回答，不构成法律意见。"
            "结合您描述的事实，建议先固定证据，再依据现行有效条文主张权利。",
            "",
            "### 法律依据",
            "",
        ]
        if articles:
            for art in articles[:3]:
                name = art.get("law_name", "")
                no = art.get("article_no", "")
                text = _clip(art.get("text", ""), 120)
                parts.append(f"- **{name}{no}**：{text}")
        else:
            parts.append("- 本次未检索到可靠条文，请勿将本回答作为法律结论使用。")

        parts += [
            "",
            "### 操作建议",
            "",
            "1. 整理并保存与争议相关的合同、凭证及沟通记录。",
            "2. 明确诉求与证据基础，评估协商、调解或诉讼的成本。",
            "3. 结合现行有效法律及司法实践，由执业律师进行人工复核。",
            "",
        ]
        return "\n".join(parts)

    # ------------------------------------------------------------------
    # 合同审查
    # ------------------------------------------------------------------
    def _review(self, payload: dict[str, Any]) -> dict[str, Any]:
        contract_type = payload.get("contract_type", "sales")
        clauses: list[dict[str, Any]] = payload.get("clauses", []) or []
        retrieved: list[dict[str, Any]] = payload.get("retrieved", []) or []
        full_text = "\n".join(c.get("text", "") for c in clauses)

        risks: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []

        def match_basis(*keywords: str) -> list[int]:
            ids: list[int] = []
            for idx, art in enumerate(retrieved, start=1):
                blob = f"{art.get('law_name','')}{art.get('article_no','')}{art.get('text','')}"
                if any(k and k in blob for k in keywords):
                    ids.append(idx)
                if len(ids) >= 2:
                    break
            return ids

        def clause_with(kws: list[str]) -> dict[str, Any] | None:
            for c in clauses:
                if any(k in c.get("text", "") for k in kws):
                    return c
            return None

        def add_risk(
            level: str,
            risk_type: str,
            clause: dict[str, Any] | None,
            description: str,
            suggestion: str,
            suggested_clause: str,
            basis_kws: tuple[str, ...],
        ) -> None:
            clause_text = clause.get("text", "") if clause else ""
            location = (
                (clause.get("heading") or f"第{clause.get('index')}段") if clause else "全文未发现相关条款"
            )
            basis_ids = match_basis(*basis_kws)
            risks.append(
                {
                    # 旧版字段：兼容既有结果页与历史数据
                    "risk_level": level,
                    "risk_type": risk_type,
                    "clause_index": clause.get("index") if clause else None,
                    "clause_location": location,
                    "original_text": _clip(clause_text) if clause else "",
                    "description": description,
                    "suggestion": suggestion,
                    "suggested_clause": suggested_clause,
                    "legal_basis_ids": basis_ids,
                    # 新版编辑指令：走锚定与补丁链路
                    "riskLevel": level,
                    "riskType": "",
                    "clause": location,
                    "op": "replace" if (clause and suggested_clause) else "custom",
                    "anchor": {"quote": clause_text, "occurrence": 1} if clause_text else {"quote": ""},
                    "revised": suggested_clause if clause else "",
                    "reason": description,
                    "suggestionExample": suggested_clause,
                    "legalBasisIds": basis_ids,
                    "needsReview": not bool(clause),
                    "confidence": 0.82 if clause else 0.4,
                }
            )

        # --- 付款条款明确性 ---
        pay_clause = clause_with(["付款", "支付", "价款", "货款", "租金", "报酬", "工资"])
        if pay_clause:
            pt = pay_clause.get("text", "")
            if not any(k in pt for k in ["日内", "日前", "之前", "以前", "期限", "当月", "每月", "每季度"]):
                add_risk(
                    "medium",
                    "付款期限不明确",
                    pay_clause,
                    "付款条款约定了价款，但未明确付款的具体时间或期限，易引发迟延付款争议。",
                    "建议补充明确的付款时间节点，例如“甲方应于收到发票之日起 10 日内付清”。",
                    "甲方应于收到乙方开具的合法有效发票之日起十个工作日内，以银行转账方式付清全部价款。",
                    ("合同", "价款", "支付", "履行"),
                )

        # --- 违约金比例 ---
        breach_clause = clause_with(["违约", "违约金"])
        if breach_clause:
            bt = breach_clause.get("text", "")
            if not any(k in bt for k in ["%", "％", "比例", "万分之", "千分之", "日万分", "金额"]):
                add_risk(
                    "medium",
                    "违约责任计算标准不明确",
                    breach_clause,
                    "约定了违约责任，但未明确违约金比例或计算方式，可能导致损失举证困难。",
                    "建议明确违约金比例或计算方法，并约定不足以弥补损失时的补充赔偿责任。",
                    "任何一方违约的，应向守约方支付合同总价款 20% 的违约金；违约金不足以弥补损失的，还应赔偿实际损失。",
                    ("违约", "赔偿", "民法典"),
                )

        # --- 争议解决方式 ---
        dispute_clause = clause_with(["争议", "诉讼", "仲裁", "管辖"])
        if dispute_clause:
            dt = dispute_clause.get("text", "")
            if not any(k in dt for k in ["法院", "仲裁委员会", "仲裁委", "管辖"]):
                add_risk(
                    "low",
                    "争议解决方式不明确",
                    dispute_clause,
                    "提及争议解决但未明确约定诉讼法院或仲裁机构，可能影响争议处理的效率与便利。",
                    "建议明确约定管辖法院或仲裁机构。",
                    "因本合同引起的争议，双方应友好协商解决；协商不成的，任何一方可向合同签订地有管辖权的人民法院提起诉讼。",
                    ("争议", "诉讼", "管辖", "民事诉讼法"),
                )

        # --- 缺失条款检查（通用 + 类型特有） ---
        type_missing = _TYPE_MISSING.get(contract_type, {})
        for clause_type, (kws, level) in {**_COMMON_MISSING, **type_missing}.items():
            if not any(k in full_text for k in kws):
                missing.append(
                    {
                        "clause_type": clause_type,
                        "importance": level,
                        "note": f"全文未发现“{clause_type}”相关约定，建议补充完善。",
                    }
                )

        # --- 主体信息缺失 ---
        if not any(k in full_text for k in ["甲方", "乙方", "当事人", "出租方", "承租方", "用人单位"]):
            missing.append(
                {
                    "clause_type": "合同主体信息",
                    "importance": "high",
                    "note": "未明确合同当事人信息，建议补充双方名称、住所及联系方式。",
                }
            )

        # 兜底：至少给出一条提示
        if not risks and not missing:
            add_risk(
                "info",
                "未发现明显风险点",
                clauses[0] if clauses else None,
                "根据当前规则未识别到明显风险，但仍建议由律师结合交易背景人工复核。",
                "建议补充完整权利义务条款并进行人工审核。",
                "",
                ("合同",),
            )

        level_order = {"high": 3, "medium": 2, "low": 1, "info": 0}
        overall = max(
            [r["risk_level"] for r in risks] + [m["importance"] for m in missing] + ["info"],
            key=lambda x: level_order.get(x, 0),
        )
        high_n = sum(1 for r in risks if r["risk_level"] == "high") + sum(1 for m in missing if m["importance"] == "high")

        summary = (
            f"本次审查共识别 {len(risks)} 项条款风险、{len(missing)} 项缺失条款提示，其中高风险 {high_n} 项。"
            "以下为模拟模型演示输出，仅供专业人员参考，须结合原始材料及现行有效法律人工复核。"
        )

        return {
            "overall_summary": summary,
            "overall_risk_level": overall,
            "risks": risks,
            "missing_clauses": missing,
        }

    # ------------------------------------------------------------------
    # 法律咨询
    # ------------------------------------------------------------------
    def _consult(self, payload: dict[str, Any]) -> dict[str, Any]:
        question = (payload.get("question") or "").strip()
        retrieved: list[dict[str, Any]] = payload.get("retrieved", []) or []

        basis_ids = list(range(1, min(len(retrieved), 3) + 1))
        has_basis = bool(basis_ids)

        conclusion = (
            f"针对您的问题“{_clip(question, 40)}”，以下为模拟模型的演示性分析。"
            if question
            else "以下为模拟模型的演示性分析。"
        )
        analysis = (
            "当前系统运行在【模拟模型】模式，未接入真实大模型，本回答仅用于演示系统流程，"
            "不构成任何法律意见。"
        )
        if has_basis:
            analysis += "系统已从法律知识库检索到相关条文（见下方法律依据），可在设置中切换真实模型获得更完整的分析。"
        else:
            analysis += "系统未检索到可靠法律依据，本回答未获得知识库支持，请勿作为法律结论使用。"

        missing_info = []
        if len(question) < 15:
            missing_info.append("问题描述较简略，建议补充具体事实、时间、主体及争议焦点。")
        missing_info.append("请补充相关合同文本、往来证据及关键时间节点，以便进一步分析。")

        return {
            "conclusion": conclusion,
            "analysis": analysis,
            "legal_basis_ids": basis_ids,
            "recommendations": [
                "整理并保存与争议相关的合同、凭证及沟通记录。",
                "结合现行有效法律及司法实践，由执业律师进行人工复核。",
                "如需进一步行动，建议先明确诉求与证据基础。",
            ],
            "missing_info": missing_info,
            "risk_warning": "以上为模拟模型演示内容，仅供专业人员参考，须结合原始材料及现行有效法律进行人工复核。",
        }