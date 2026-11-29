"""合同审查工作台：锚定、统一契约与补丁应用。

职责边界：
- 把 Agent 的 risks / anchor 转成前端可消费的 document + changes；
- 生成稳定的 changeId / anchorId；
- 锚定失败不静默丢弃，标记 anchorFailed 进入待人工确认；
- clean 版由程序按已采纳补丁应用生成，不调模型重写全文。

锚定顺序：quote 精确匹配 → 归一化空白/全半角/标点后匹配 → 限定条款范围模糊匹配 → 失败。
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Iterable

from ..enums import AnchorStatus, ChangeStatus, RiskLevel
from ..schemas import ClauseSegment, RiskItem

SCHEMA_VERSION = 1

PATCH_OPS = {"replace", "delete", "insert_before", "insert_after", "rewrite_block", "insert_clause"}
INSERT_OPS = {"insert_before", "insert_after", "insert_clause"}
DELETE_OPS = {"delete"}

# 中英文标点归一到同一形态，避免模型补标点导致锚定失败
_PUNCT_MAP = str.maketrans(
    {
        "，": ",",
        "。": ".",
        "；": ";",
        "：": ":",
        "！": "!",
        "？": "?",
        "（": "(",
        "）": ")",
        "【": "[",
        "】": "]",
        "《": "<",
        "》": ">",
        "、": ",",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "—": "-",
        "－": "-",
        "～": "~",
        "　": "",
    }
)

FUZZY_THRESHOLD = 0.72


def _short_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    """归一化文本并保留每个归一化字符到原文下标的映射。"""
    chars: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        folded = unicodedata.normalize("NFKC", ch).translate(_PUNCT_MAP)
        if not folded:
            continue
        chars.append(folded)
        index.extend([i] * len(folded))
    return "".join(chars), index


def _iter_occurrences(haystack: str, needle: str) -> list[int]:
    positions: list[int] = []
    if not needle:
        return positions
    start = 0
    while True:
        pos = haystack.find(needle, start)
        if pos < 0:
            break
        positions.append(pos)
        start = pos + max(1, len(needle))
    return positions


def _pick(positions: list[int], occurrence: int) -> int:
    if not positions:
        return -1
    idx = max(1, int(occurrence or 1)) - 1
    return positions[min(idx, len(positions) - 1)]


def locate_quote(block_text: str, quote: str, occurrence: int = 1) -> tuple[int, int, str]:
    """在块文本中定位 quote，返回 (start, end, quality)。quality ∈ exact/normalized/fuzzy/failed。"""
    quote = (quote or "").strip()
    if not quote or not block_text:
        return -1, -1, AnchorStatus.FAILED.value

    exact = _iter_occurrences(block_text, quote)
    if exact:
        start = _pick(exact, occurrence)
        return start, start + len(quote), AnchorStatus.OK.value

    norm_quote, _ = _norm_with_map(quote)
    norm_block, block_map = _norm_with_map(block_text)
    if norm_quote and norm_block:
        norm_hits = _iter_occurrences(norm_block, norm_quote)
        if norm_hits:
            pos = _pick(norm_hits, occurrence)
            start = block_map[pos]
            end = block_map[pos + len(norm_quote) - 1] + 1
            return start, end, AnchorStatus.OK.value

        if len(norm_quote) >= 8:
            matcher = SequenceMatcher(None, norm_quote, norm_block, autojunk=False)
            match = matcher.find_longest_match(0, len(norm_quote), 0, len(norm_block))
            if match.size and match.size / len(norm_quote) >= FUZZY_THRESHOLD:
                start = block_map[match.b]
                end = block_map[match.b + match.size - 1] + 1
                return start, end, AnchorStatus.FUZZY.value

    return -1, -1, AnchorStatus.FAILED.value


def _clause_key(text: str) -> str:
    """从条款号/标题抽出可比对的关键词，如“第5.2条”取“5.2”。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    match = re.search(r"第\s*([0-9一二三四五六七八九十百零〇\.]+)\s*条", raw)
    if match:
        return match.group(1)
    return raw[:12]


def _candidate_blocks(
    blocks: list[dict[str, Any]], clause_index: int | None, clause: str
) -> list[dict[str, Any]]:
    if clause_index is not None:
        scoped = [b for b in blocks if b["clause_index"] == clause_index]
        if scoped:
            return scoped
    key = _clause_key(clause)
    if key:
        scoped = [
            b
            for b in blocks
            if key in (b.get("heading") or "") or key in (b.get("text") or "")[:40]
        ]
        if scoped:
            return scoped
    return blocks


def _block_id(clause: ClauseSegment) -> str:
    return f"b{clause.index}"


def _change_id(risk: RiskItem, ordinal: int) -> str:
    base = risk.id or _short_hash(f"{risk.risk_type}|{risk.original_text}|{risk.revised_text}")
    return f"c_{base}"


def _anchor_id(block_id: str, start: int, end: int) -> str:
    return f"a_{block_id}_{start}_{end}"


def _op_of(risk: RiskItem) -> str:
    op = (risk.op or "custom").strip().lower()
    return op if op else "custom"


def is_patchable(op: str, revised: str, anchor_status: str) -> bool:
    if anchor_status == AnchorStatus.FAILED.value or op not in PATCH_OPS:
        return False
    if op in DELETE_OPS:
        return True
    return bool(revised.strip())


def build_workbench(
    *,
    review_id: str,
    risks: Iterable[RiskItem],
    clauses: list[ClauseSegment],
    status_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """把审查结果转成工作台统一契约。

    status_map 传入上次持久化的 change，用于保留用户已做的状态、批注与改写建议。
    """
    blocks = [
        {
            "block_id": _block_id(c),
            "clause_index": c.index,
            "heading": c.heading or "",
            "text": c.text,
        }
        for c in clauses
    ]
    status_map = status_map or {}
    changes: list[dict[str, Any]] = []

    for ordinal, risk in enumerate(risks, start=1):
        op = _op_of(risk)
        quote = (risk.anchor_quote or risk.original_text or "").strip()
        revised = risk.revised_text or ""
        candidates = _candidate_blocks(blocks, risk.clause_index, risk.clause_location)

        located_block: dict[str, Any] | None = None
        start = end = -1
        quality = AnchorStatus.FAILED.value
        # 先在本条款范围内找，找不到再退回全篇，避免跨条款误挂
        for pool in (candidates, blocks):
            for block in pool:
                s, e, q = locate_quote(block["text"], quote, 1)
                if q != AnchorStatus.FAILED.value:
                    located_block, start, end, quality = block, s, e, q
                    break
            if located_block is not None:
                break

        change_id = _change_id(risk, ordinal)
        previous = status_map.get(change_id) or {}
        if located_block is not None:
            anchor_id = _anchor_id(located_block["block_id"], start, end)
            block_id = located_block["block_id"]
            clause_index = located_block["clause_index"]
        else:
            anchor_id = f"a_failed_{change_id}"
            block_id = ""
            clause_index = risk.clause_index

        note = ""
        if quality == AnchorStatus.FAILED.value:
            note = "原文已变化或无法逐字定位，请手动确认位置"
        elif quality == AnchorStatus.FUZZY.value:
            note = "近似匹配定位，请核对原文范围"
        elif risk.needs_review:
            note = "模型标记需人工确认"

        patchable = is_patchable(op, revised, quality)

        changes.append(
            {
                "change_id": change_id,
                "anchor_id": anchor_id,
                "block_id": block_id,
                "clause_index": clause_index,
                "clause": risk.clause_location or (f"第{clause_index}段" if clause_index else ""),
                "op": op,
                "original_text": quote,
                "revised_text": revised,
                "reason": risk.description or "",
                "risk_type": risk.risk_type or "",
                "risk_level": risk.risk_level.value,
                "suggestion": risk.suggestion or "",
                "suggestion_example": risk.suggested_clause or "",
                "legal_basis": [c.model_dump(mode="json") for c in risk.legal_basis],
                "status": (previous.get("status") or ChangeStatus.PENDING.value),
                "comments": previous.get("comments") or [],
                "anchor_status": quality,
                "anchor_note": note,
                "start": start,
                "end": end,
                "occurrence": 1,
                "patchable": patchable,
                "confidence": risk.confidence,
            }
        )

    return {
        "review_id": review_id,
        "schema_version": SCHEMA_VERSION,
        "document": {"blocks": blocks},
        "changes": changes,
        "stats": compute_stats(changes),
    }


def compute_stats(changes: list[dict[str, Any]]) -> dict[str, int]:
    stats = {
        "total": len(changes),
        "pending": 0,
        "accepted": 0,
        "rejected": 0,
        "ignored": 0,
        "anchor_failed": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "info": 0,
    }
    for ch in changes:
        status = ch.get("status") or ChangeStatus.PENDING.value
        if status in ("pending", "accepted", "rejected", "ignored"):
            stats[status] += 1
        if ch.get("anchor_status") == AnchorStatus.FAILED.value:
            stats["anchor_failed"] += 1
        level = ch.get("risk_level") or RiskLevel.INFO.value
        if level in ("high", "medium", "low", "info"):
            stats[level] += 1
    return stats


def sort_changes(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按文档顺序排序：块序号 → 起始偏移 → 未定位的排最后。"""
    block_order = {}
    for ch in changes:
        block_order.setdefault(ch.get("block_id") or "zzz", len(block_order))

    def key(ch: dict[str, Any]) -> tuple[int, int, str]:
        block = ch.get("block_id") or ""
        return (
            block_order.get(block or "zzz", 9999),
            ch.get("start", -1) if ch.get("start", -1) >= 0 else 10**9,
            ch.get("change_id", ""),
        )

    return sorted(changes, key=key)


def select_applied(
    changes: list[dict[str, Any]], block_id: str | None = None
) -> list[dict[str, Any]]:
    """挑出真正要应用进正文的补丁：已采纳且可补丁化，按位置不重叠。

    偏移是块内偏移，因此重叠判定必须在同一块内进行；block_id 为 None 时按批内位置判断，
    仅用于统计“实际生效条数”。
    """
    pool = [
        c
        for c in changes
        if c.get("status") == ChangeStatus.ACCEPTED.value
        and c.get("patchable")
        and c.get("anchor_status") != AnchorStatus.FAILED.value
        and (block_id is None or c.get("block_id") == block_id)
    ]
    chosen: list[dict[str, Any]] = []
    cursor = -1
    last_block: str | None = None
    for ch in sort_changes(pool):
        start, end = ch.get("start", -1), ch.get("end", -1)
        if start < 0 or end < start:
            continue
        block = ch.get("block_id")
        if block != last_block:
            cursor = -1
            last_block = block
        if start < cursor:
            # 变更重叠：保留前一条，其余在报告中标注，可通过撤销重做调整
            continue
        chosen.append(ch)
        cursor = end
    return chosen


def apply_patches(text: str, changes: list[dict[str, Any]]) -> str:
    """把已采纳的补丁应用到块文本。纯字符串拼接，不做 Markdown 源码替换式高亮。

    changes 必须已限定在同一块内（调用方按 block_id 过滤）。
    """
    applied = select_applied(changes)
    if not applied:
        return text
    out: list[str] = []
    cursor = 0
    for ch in applied:
        start, end = ch["start"], ch["end"]
        if start < cursor:
            continue
        out.append(text[cursor:start])
        op = ch.get("op")
        revised = ch.get("revised_text") or ""
        excerpt = text[start:end]
        if op == "replace":
            out.append(revised)
        elif op == "delete":
            pass
        elif op == "insert_before":
            out.append(revised)
            out.append(excerpt)
        elif op == "insert_after":
            out.append(excerpt)
            out.append(revised)
        elif op in ("rewrite_block", "insert_clause"):
            out.append(revised)
        else:
            out.append(excerpt)
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def group_by_block(changes: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for ch in sort_changes(changes):
        block = ch.get("block_id") or ""
        if not block:
            continue
        grouped.setdefault(block, []).append(ch)
    return grouped
