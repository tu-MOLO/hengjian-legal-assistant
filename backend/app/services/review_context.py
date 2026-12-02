"""审查输入构造的纯函数：长度压缩、预算分配、告警清洗与检索查询聚合。

这里的压缩只做原文切片的取舍，绝不改写句子，保证模型输出的 anchor.quote
能够逐字回指到合同原文。
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

OMISSION_MARK = "〔中段省略〕"

CLAUSE_HEAD_CHARS = 1200
CLAUSE_TAIL_CHARS = 400
ARTICLE_HEAD_CHARS = 500
ARTICLE_TAIL_CHARS = 200

# 刻意使用复合词而非“年/月/日”单字，否则几乎所有句子都会被命中。
_KEYWORDS_MONEY = (
    "金额", "价款", "价格", "付款", "支付", "费用", "发票", "结算",
    "违约金", "赔偿", "定金", "保证金", "租金", "利息", "利率", "报酬",
    "￥", "¥", "%", "％",
)
_KEYWORDS_DATE = (
    "期限", "之日起", "之前", "届满", "生效", "到期", "工作日",
    "日内", "年内", "当日", "次日", "按期", "逾期",
)
_KEYWORDS_DUTY = (
    "应当", "必须", "不得", "禁止", "承担", "负责", "保证", "承诺",
    "义务", "有权", "视为", "擅自", "及时", "提前",
)
_KEYWORDS_RISK = (
    "违约", "解除", "终止", "争议", "仲裁", "诉讼", "管辖", "保密",
    "知识产权", "不可抗力", "担保", "抵押", "质押", "验收", "质量",
)
CLAUSE_KEYWORDS = _KEYWORDS_MONEY + _KEYWORDS_DATE + _KEYWORDS_DUTY + _KEYWORDS_RISK
ARTICLE_KEYWORDS = (
    "应当", "不得", "可以", "视为", "承担", "无效", "赔偿",
    "责任", "期限", "例外", "依照", "违反",
)

_SENT_END_RE = re.compile(r"[。！？；!?;]+|\n+")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

_TOPIC_RULES = (
    ("付款与价款", ("付款", "价款", "支付", "费用", "发票", "结算", "价格")),
    ("交付与验收", ("交付", "验收", "交货", "成果", "质量", "服务")),
    ("期限与终止", ("期限", "生效", "解除", "终止", "届满", "续约")),
    ("违约责任", ("违约", "赔偿", "违约金", "损失", "责任")),
    ("担保与保证", ("担保", "保证", "抵押", "质押", "定金")),
    ("保密与知识产权", ("保密", "知识产权", "著作权", "专利", "商业秘密")),
    ("争议解决", ("争议", "仲裁", "诉讼", "管辖", "法律适用")),
    ("主体与资质", ("甲方", "乙方", "主体", "资质", "授权", "代表")),
)


def _sentence_bounds(text: str) -> list[tuple[int, int]]:
    """返回原文的精确切片边界，每片含句末标点。"""
    bounds: list[tuple[int, int]] = []
    start = 0
    for match in _SENT_END_RE.finditer(text):
        if match.end() > start:
            bounds.append((start, match.end()))
            start = match.end()
    if start < len(text):
        bounds.append((start, len(text)))
    return bounds


def _end_at_least(bounds: list[tuple[int, int]], n: int) -> int:
    """从头累计到不少于 n 个字符的完整句末尾。"""
    if n <= 0:
        return 0
    for _start, end in bounds:
        if end >= n:
            return end
    return bounds[-1][1] if bounds else 0


def _length_from_end_at_least(bounds: list[tuple[int, int]], n: int) -> int:
    """从尾部累计不少于 n 个字符，返回其字符数。"""
    total = 0
    for start, end in reversed(bounds):
        total += end - start
        if total >= n:
            return total
    return total


def _score(sentence: str, keywords: Sequence[str]) -> int:
    return min(3, sum(1 for kw in keywords if kw in sentence))


def compress_text(
    text: str,
    *,
    limit: int,
    head_chars: int,
    tail_chars: int,
    keywords: Sequence[str] = CLAUSE_KEYWORDS,
) -> str:
    """短文本原文直返；长文本保留开头、关键词句与结尾，段间插入省略标记。

    每个输出片段都是 ``text[s:e]`` 的精确切片，句子绝不改写、概括或补标点。
    """
    text = text or ""
    if len(text) <= limit:
        return text

    bounds = _sentence_bounds(text)
    if not bounds:
        return text[:limit]

    head_end = _end_at_least(bounds, head_chars)
    tail_length = _length_from_end_at_least(bounds, tail_chars)
    tail_start = max(head_end, len(text) - tail_length)

    pieces: list[tuple[int, int]] = [(0, head_end)]
    candidates = [
        (start, end, _score(text[start:end], keywords))
        for start, end in bounds
        if start >= head_end and end <= tail_start and end > start
    ]
    budget = max(
        0,
        limit - head_end - (len(text) - tail_start) - 2 * len(OMISSION_MARK),
    )

    picked = [
        (start, end, score)
        for start, end, score in candidates
        if score > 0 and (end - start) <= budget
    ]
    picked.sort(key=lambda item: (-item[2], item[0]))
    chosen: list[tuple[int, int]] = []
    used = 0
    for start, end, _score_value in picked:
        if used + (end - start) > budget:
            continue
        chosen.append((start, end))
        used += end - start
    if not chosen:
        first = next(
            ((start, end) for start, end, _s in candidates if (end - start) <= budget),
            None,
        )
        if first is not None:
            chosen = [first]

    chosen.sort(key=lambda item: item[0])
    pieces.extend(chosen)
    pieces.append((tail_start, len(text)))

    out: list[str] = []
    previous_end = 0
    for start, end in pieces:
        if start > previous_end:
            out.append(OMISSION_MARK)
        out.append(text[start:end])
        previous_end = end
    return "".join(out)


def effective_clause_limit(count: int, settings: Any) -> int:
    """总量预算下的自适应单条上限。"""
    return min(
        settings.review_clause_char_limit,
        max(600, settings.review_clause_total_budget // max(1, count)),
    )


def sanitize_warnings(raw: Sequence[str] | None) -> list[str]:
    """前端回传的告警是不可信输入：限量、限长、去控制字符、去重。"""
    out: list[str] = []
    for item in (raw or [])[:10]:
        cleaned = _CTRL_RE.sub(" ", str(item)).strip()[:200]
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out


def _topic_key(clause: Any) -> str:
    # 条款标题常是“第X条”这类无区分度的序号，必须与正文开头合并才能判主题。
    text = f"{clause.heading or ''} {(clause.text or '')[:80]}"
    for name, keywords in _TOPIC_RULES:
        if any(kw in text for kw in keywords):
            return name
    return "其他条款"


def _even_cap(items: list[str], n: int) -> list[str]:
    if len(items) <= n or n <= 1:
        return items[:n]
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


_CLAUSE_NO_RE = re.compile(r"^\s*第\s*[一二三四五六七八九十百千零〇0-9]+\s*条\s*")


def _query_heading(clause: Any) -> str:
    """条款标题去掉序号前缀再进检索查询。

    保留「违约责任」这类主题词，剥掉「第六条」这类序号——后者会被检索器
    误判为法条精确引用，导致向量与关键词两路召回被短路。
    """
    head = (getattr(clause, "heading", "") or "").strip()
    return _CLAUSE_NO_RE.sub("", head).strip()


def build_rag_queries(clauses: Sequence[Any], *, max_queries: int = 8) -> list[str]:
    """按主题聚合条款生成检索查询，使长合同后半段条款也参与法律依据检索。"""
    if not clauses:
        return []
    if len(clauses) <= max_queries:
        return [
            f"{_query_heading(c)} {c.text[:360]}".strip() for c in clauses
        ]

    groups: dict[str, list[Any]] = {}
    for clause in clauses:
        groups.setdefault(_topic_key(clause), []).append(clause)

    queries: list[str] = []
    for topic, items in groups.items():
        parts = [topic]
        # 标题只保留主题词，必须带上正文开头，query 才有实际检索意义。
        parts.extend(
            f"{_query_heading(c)} {c.text[:60]}".strip() for c in items[:8]
        )
        # 组内高风险条款优先补全文片段，避免被前几条普通条款稀释。
        risky = [c for c in items if any(kw in c.text for kw in _KEYWORDS_RISK)]
        detail_items = (risky + [c for c in items if c not in risky])[:3]
        parts.extend(c.text[:120] for c in detail_items)
        queries.append(" ".join(parts)[:800])
    return _even_cap([q for q in queries if q], max_queries)
