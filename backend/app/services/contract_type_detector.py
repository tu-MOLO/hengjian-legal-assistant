"""合同类型自动识别：按标题与正文开头的关键词打分推荐预设类型。

这是纯规则实现，零成本、零延迟、结果可解释。识别只用于前端预填，用户始终
可以手动改动。非空文本未命中任何预设时归为自定义类型（OTHER），避免把未知
合同误标成某个预设；空文本不预填，返回 None。
"""
from __future__ import annotations

import re

from ..enums import ContractType

# 标题权重高于正文：合同首行「XX合同」通常直接给出类型。
TITLE_WEIGHT = 3
BODY_WEIGHT = 1
BODY_SCAN_CHARS = 600

# 关键词命中给出 1 分（单词）或 2 分（强特征词），再乘以位置权重。
_RULES: list[tuple[ContractType, tuple[tuple[str, int], ...]]] = [
    (ContractType.LABOR, (("劳动合同", 3), ("用工", 2), ("劳动者", 2), ("试用期", 1), ("工资", 1), ("社会保险", 1))),
    (ContractType.CONSTRUCTION, (("建设工程", 3), ("施工合同", 3), ("工程承包", 2), ("竣工", 1), ("工程款", 2), ("承包人", 1))),
    (ContractType.LEASE, (("租赁合同", 3), ("出租", 2), ("承租", 2), ("租金", 2), ("押金", 1), ("租赁期限", 2))),
    (ContractType.TECHNOLOGY, (("技术合同", 3), ("技术开发", 3), ("技术转让", 3), ("技术秘密", 1), ("成果归属", 2))),
    (ContractType.IP, (("知识产权", 3), ("专利许可", 3), ("著作权", 2), ("商标使用", 2), ("权属", 1))),
    (ContractType.TRANSPORT, (("运输合同", 3), ("货运", 2), ("承运人", 2), ("托运人", 2), ("运费", 2), ("货损", 1))),
    (ContractType.INVESTMENT, (("投资协议", 3), ("借款合同", 3), ("民间借贷", 3), ("出资", 2), ("认缴", 2), ("分红", 1), ("融资租赁", 2))),
    (ContractType.GUARANTEE, (("保证合同", 3), ("担保合同", 3), ("抵押合同", 3), ("保证人", 2), ("担保范围", 2), ("保证期间", 2))),
    (ContractType.SERVICE, (("服务合同", 3), ("技术服务", 2), ("服务外包", 2), ("服务标准", 2), ("委托服务", 2))),
    (ContractType.SALES, (("买卖合同", 3), ("采购合同", 3), ("购销合同", 3), ("货物", 1), ("价款", 1), ("交付", 1), ("验收", 1))),
]

_GENERIC_TITLES = {"合同", "协议", "协议书", "合同书", "合作协议", "服务协议"}


def suggest_custom_name(text: str) -> str | None:
    """从标题提取自定义合同类型名，供前端预填；提取不到时返回 None。"""
    if not text or not text.strip():
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None
    title = re.sub(r"^[\s#、.．\-—第《〈\[【（(]+", "", lines[0]).strip()
    title = re.sub(r"[\s:：\-—.．》〉\]】）)]+$", "", title).strip()
    if not title or title in _GENERIC_TITLES or len(title) > 60:
        return None
    return title


def detect_contract_type(text: str) -> ContractType | None:
    """根据合同文本推荐类型；空文本返回 None，未命中预设一律归为 OTHER。"""
    if not text or not text.strip():
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0] if lines else ""
    body = "\n".join(lines[:12])[:BODY_SCAN_CHARS]

    scores: dict[ContractType, int] = {t: 0 for t in ContractType}
    for contract_type, keywords in _RULES:
        for word, strength in keywords:
            if word in title:
                scores[contract_type] += strength * TITLE_WEIGHT
            elif word in body:
                scores[contract_type] += strength * BODY_WEIGHT

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if not ranked or ranked[0][1] < 3:
        return ContractType.OTHER
    # 并列最高分时视为无法区分，归为自定义而不是随意挑一个。
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return ContractType.OTHER
    return ranked[0][0]
