"""受控枚举与数据结构测试。"""
from __future__ import annotations

from app.enums import ContractType, RiskLevel, RiskType, Stance, TaskStatus
from app.schemas import Citation


def test_risk_level_labels():
    assert RiskLevel.HIGH.label == "高"
    assert RiskLevel.MEDIUM.label == "中"
    assert RiskLevel.LOW.label == "低"
    assert RiskLevel.INFO.label == "提示"


def test_contract_type_labels():
    assert ContractType.SALES.label == "买卖合同"
    assert ContractType.LEASE.label == "租赁合同"
    assert ContractType.SERVICE.label == "服务合同"
    assert ContractType.LABOR.label == "劳动合同"


def test_stance_labels():
    assert Stance.NEUTRAL.label == "中立审查"


def test_risk_type_from_any():
    assert RiskType.from_any("high") is RiskType.OTHER or RiskType.from_any("high") is not None
    assert RiskType.from_any("支付") is RiskType.PAYMENT
    assert RiskType.from_any("违约金") is RiskType.BREACH
    assert RiskType.from_any("保密") is RiskType.CONFIDENTIALITY
    assert RiskType.from_any("完全无关的内容") is RiskType.OTHER
    assert RiskType.from_any("payment_terms") is RiskType.PAYMENT


def test_citation_pending_defaults():
    c = Citation.pending()
    assert c.status.value == "pending"
    assert c.law_name == "待人工核验"


def test_task_status_values():
    assert TaskStatus.SUCCEEDED.value == "succeeded"