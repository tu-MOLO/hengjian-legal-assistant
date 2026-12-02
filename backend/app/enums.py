"""受控枚举定义。

风险等级、风险类型、任务状态等关键字段使用受控枚举，避免模型输出自由文本导致校验失败。
"""
from __future__ import annotations

from enum import Enum


class RiskLevel(str, Enum):
    """风险等级。信息用于受控校验。"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"

    @property
    def label(self) -> str:
        return {
            RiskLevel.HIGH: "高",
            RiskLevel.MEDIUM: "中",
            RiskLevel.LOW: "低",
            RiskLevel.INFO: "提示",
        }[self]


class TaskStatus(str, Enum):
    """任务状态。"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ContractType(str, Enum):
    """审查支持的合同类型：常用预设 + 兜底的自定义类型。"""

    SALES = "sales"
    LEASE = "lease"
    SERVICE = "service"
    LABOR = "labor"
    CONSTRUCTION = "construction"
    TECHNOLOGY = "technology"
    IP = "ip"
    TRANSPORT = "transport"
    INVESTMENT = "investment"
    GUARANTEE = "guarantee"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            ContractType.SALES: "买卖合同",
            ContractType.LEASE: "租赁合同",
            ContractType.SERVICE: "服务合同",
            ContractType.LABOR: "劳动合同",
            ContractType.CONSTRUCTION: "建设工程合同",
            ContractType.TECHNOLOGY: "技术合同",
            ContractType.IP: "知识产权合同",
            ContractType.TRANSPORT: "运输合同",
            ContractType.INVESTMENT: "投资借贷合同",
            ContractType.GUARANTEE: "担保合同",
            ContractType.OTHER: "其他合同",
        }[self]

    @property
    def is_preset(self) -> bool:
        return self is not ContractType.OTHER

    @classmethod
    def preset_values(cls) -> list["ContractType"]:
        return [x for x in cls if x.is_preset]


class Stance(str, Enum):
    """审查立场。"""

    NEUTRAL = "neutral"
    PARTY_A = "party_a"
    PARTY_B = "party_b"

    @property
    def label(self) -> str:
        return {
            Stance.NEUTRAL: "中立审查",
            Stance.PARTY_A: "甲方立场",
            Stance.PARTY_B: "乙方立场",
        }[self]


class SourceType(str, Enum):
    """合同来源类型。"""

    UPLOAD = "upload"
    PASTE = "paste"
    SAMPLE = "sample"


class MessageRole(str, Enum):
    """对话消息角色。"""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class BasisStatus(str, Enum):
    """法律依据核验状态。检索命中为 verified，否则 pending（待人工核验）。"""

    VERIFIED = "verified"
    PENDING = "pending"


class ChangeStatus(str, Enum):
    """工作台单条变更的处理状态。只管状态，不触发模型调用。"""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    IGNORED = "ignored"

    @property
    def label(self) -> str:
        return {
            ChangeStatus.PENDING: "待处理",
            ChangeStatus.ACCEPTED: "已采纳",
            ChangeStatus.REJECTED: "已拒绝",
            ChangeStatus.IGNORED: "已忽略",
        }[self]


class AnchorStatus(str, Enum):
    """锚定质量。failed 的变更进入待人工确认，不静默丢弃。"""

    OK = "ok"
    FUZZY = "fuzzy"
    FAILED = "failed"


class RiskType(str, Enum):
    """受控风险类型枚举。模型输出经归一化映射到此处，展示用中文标签。"""

    PAYMENT = "payment_terms"
    CONSIDERATION = "consideration_terms"
    DELIVERY = "delivery_acceptance"
    BREACH = "breach_liability"
    DISPUTE = "dispute_resolution"
    SUBJECT = "subject_information"
    CONFIDENTIALITY = "confidentiality"
    TERMINATION = "termination"
    DURATION = "term_duration"
    QUALITY = "quality_warranty"
    LABOR = "labor_obligation"
    COMPLIANCE = "legal_compliance"
    MISSING = "missing_clause"
    OTHER = "other"
    NONE = "no_risk"

    @property
    def label(self) -> str:
        return {
            RiskType.PAYMENT: "付款条款风险",
            RiskType.CONSIDERATION: "价款与对价风险",
            RiskType.DELIVERY: "交付验收风险",
            RiskType.BREACH: "违约责任风险",
            RiskType.DISPUTE: "争议解决风险",
            RiskType.SUBJECT: "主体信息风险",
            RiskType.CONFIDENTIALITY: "保密条款风险",
            RiskType.TERMINATION: "解除终止风险",
            RiskType.DURATION: "期限约定风险",
            RiskType.QUALITY: "质量保证风险",
            RiskType.LABOR: "劳动用工风险",
            RiskType.COMPLIANCE: "合法性合规风险",
            RiskType.MISSING: "重要条款缺失",
            RiskType.OTHER: "其他风险",
            RiskType.NONE: "未发现明显风险",
        }[self]

    @classmethod
    def from_any(cls, value: str) -> "RiskType":
        """把模型自由文本归一化到受控枚举。无法匹配则归为 OTHER。"""
        text = str(value or "").strip().lower()
        if not text:
            return cls.OTHER
        # 直接命中 code 或标签
        for member in cls:
            if text == member.value or value == member.label:
                return member
        keyword_map = [
            (cls.PAYMENT, ["付款", "支付", "payment"]),
            (cls.CONSIDERATION, ["价款", "对价", "价格", "货款", "租金", "consideration", "price"]),
            (cls.DELIVERY, ["交付", "验收", "交货", "delivery", "acceptance"]),
            (cls.BREACH, ["违约", "赔偿", "breach", "liability", "penalty"]),
            (cls.DISPUTE, ["争议", "诉讼", "仲裁", "管辖", "dispute", "jurisdiction"]),
            (cls.SUBJECT, ["主体", "当事人", "subject"]),
            (cls.CONFIDENTIALITY, ["保密", "confidential"]),
            (cls.TERMINATION, ["解除", "终止", "termination"]),
            (cls.DURATION, ["期限", "租期", "duration", "term"]),
            (cls.QUALITY, ["质量", "保修", "瑕疵", "quality", "warranty"]),
            (cls.LABOR, ["劳动", "工资", "社保", "试用期", "labor", "employment"]),
            (cls.COMPLIANCE, ["合法", "合规", "无效", "compliance"]),
            (cls.MISSING, ["缺失", "遗漏", "missing"]),
            (cls.NONE, ["无风险", "未发现", "no risk"]),
        ]
        for member, kws in keyword_map:
            if any(k in text or k in str(value or "") for k in kws):
                return member
        return cls.OTHER