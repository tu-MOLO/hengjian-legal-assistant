"""合同审查与模拟模型测试。"""
from __future__ import annotations

import asyncio

from app.config import get_settings
from app.enums import ContractType, SourceType, Stance
from app.services.contract_review import run_contract_review
from app.services.parser import parse_text
from app.services.sample_contracts import get_sample


def _review(sample_id: str, rag_enabled: bool):
    settings = get_settings()
    sample = get_sample(sample_id)
    assert sample is not None
    parse_result = parse_text(sample["text"], settings.max_text_length)
    return asyncio.run(
        run_contract_review(
            title="测试",
            filename=None,
            source_type=SourceType.SAMPLE,
            contract_type=ContractType(sample["contract_type"]),
            stance=Stance.NEUTRAL,
            parse_result=parse_result,
            rag_enabled=rag_enabled,
            settings=settings,
        )
    ), parse_result


def test_review_mock_produces_risks_and_real_original(isolated_env):
    result, parse_result = _review("sample_sales_01", rag_enabled=False)
    assert result["risks"], "应识别出风险"
    assert result["from_mock"] is True
    for risk in result["risks"]:
        if risk.clause_index is not None:
            clause = next(c for c in parse_result.clauses if c.index == risk.clause_index)
            assert risk.original_text in clause.text, "原文片段必须来自真实条款"
        # 未启用 RAG，法律依据应标记为待人工核验
        assert risk.basis_status.value == "pending"


def test_review_mock_detects_missing_clauses(isolated_env):
    result, _ = _review("sample_sales_01", rag_enabled=False)
    missing = {m.clause_type for m in result["missing_clauses"]}
    assert "保密义务" in missing
    assert "合同解除" in missing


def test_review_payment_risk_detected(isolated_env):
    result, _ = _review("sample_sales_01", rag_enabled=False)
    types = " ".join(r.risk_type for r in result["risks"])
    assert "付款" in types or "违约" in types


def test_mock_still_reads_full_clause_text(isolated_env):
    """prompt 压缩不应影响 mock：它从 payload 读取未截断原文。"""
    import asyncio

    from app.enums import ContractType, SourceType, Stance
    from app.services.contract_review import run_contract_review
    from app.services.parser import parse_text

    settings = get_settings()
    filler = "双方确认上述事项属实。" * 300
    long_clause = "第一条 标的。" + filler + "甲方应当支付价款。" + filler
    parse_result = parse_text(f"第一条 标的。{long_clause}", settings.max_text_length)
    result = asyncio.run(
        run_contract_review(
            title="长条款测试",
            filename=None,
            source_type=SourceType.PASTE,
            contract_type=ContractType.SALES,
            stance=Stance.NEUTRAL,
            parse_result=parse_result,
            rag_enabled=False,
            settings=settings,
        )
    )
    assert result["risks"]
    for risk in result["risks"]:
        if risk.clause_index is not None:
            clause = next(c for c in parse_result.clauses if c.index == risk.clause_index)
            assert risk.original_text in clause.text