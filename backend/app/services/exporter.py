"""审查结果导出：审查报告、clean 修改版、修订痕迹版。

- 审查报告：沿用报告模板，追加处理状态与锚定问题；
- clean 版：由程序按“已采纳”补丁拼接，不调用模型重写全文；
- 修订痕迹版：以 Word 修订标记（w:ins / w:del）呈现未拒绝的建议改动，可在 Word 中逐条接受或拒绝。
"""
from __future__ import annotations

import io
import itertools
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt

from ..enums import ChangeStatus
from ..schemas import ContractReviewResponse
from .prompts import DISCLAIMER
from .workbench import apply_patches, sort_changes

_LEVEL_CN = {"high": "高", "medium": "中", "low": "低", "info": "提示"}
_CN_NUM = {
    1: "一",
    2: "二",
    3: "三",
    4: "四",
    5: "五",
    6: "六",
    7: "七",
    8: "八",
}
_STATUS_CN = {
    "pending": "待处理",
    "accepted": "已采纳",
    "rejected": "已拒绝",
    "ignored": "已忽略",
}
_TRACKED_STATUSES = {ChangeStatus.ACCEPTED.value, ChangeStatus.PENDING.value}
_REVISION_AUTHOR = "衡鉴 AI"
_revision_ids = itertools.count(1)


def _set_cjk_font(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")


def _now_w3c() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# 审查报告
# ---------------------------------------------------------------------------
def export_review_docx(
    review: ContractReviewResponse, workbench: dict[str, Any] | None = None
) -> bytes:
    doc = Document()
    _set_cjk_font(doc)

    title = doc.add_heading("合同审查报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    status_of: dict[str, str] = {}
    if workbench:
        for ch in workbench.get("changes", []):
            status_of[ch.get("change_id", "")] = ch.get("status", "pending")

    info = doc.add_table(rows=0, cols=2)
    info.style = "Light Grid Accent 1"
    rows = [
        ("合同名称", review.title),
        ("合同类型", review.contract_type.label),
        ("审查立场", review.stance.label),
        ("整体风险等级", _LEVEL_CN.get(review.overall_risk_level.value, "提示")),
        ("审查方式", "启用法律知识库（RAG）" if review.rag_enabled else "未启用知识库"),
        ("生成模型", review.model_name or "—"),
        ("审查时间", review.created_at),
    ]
    if workbench:
        stats = workbench.get("stats", {})
        rows.append(
            (
                "处理进度",
                f"共 {stats.get('total', 0)} 项，待处理 {stats.get('pending', 0)} 项，"
                f"已采纳 {stats.get('accepted', 0)} 项",
            )
        )
    for k, v in rows:
        cells = info.add_row().cells
        cells[0].text = k
        cells[1].text = str(v)

    doc.add_heading("一、整体摘要", level=1)
    doc.add_paragraph(review.overall_summary or "（无）")

    doc.add_heading("二、风险明细", level=1)
    if not review.risks:
        doc.add_paragraph("未识别到明显风险点。")
    for i, r in enumerate(review.risks, start=1):
        p = doc.add_paragraph()
        run = p.add_run(f"{i}. 【{_LEVEL_CN.get(r.risk_level.value, '提示')}】{r.risk_type}")
        run.bold = True
        if r.clause_location:
            doc.add_paragraph(f"条款位置：{r.clause_location}")
        if r.original_text:
            doc.add_paragraph(f"原文片段：{r.original_text}")
        if r.revised_text:
            doc.add_paragraph(f"建议修改为：{r.revised_text}")
        doc.add_paragraph(f"风险说明：{r.description}")
        doc.add_paragraph(f"修改建议：{r.suggestion}")
        if r.suggested_clause:
            doc.add_paragraph(f"建议条款示例：{r.suggested_clause}")
        if r.legal_basis:
            basis_text = "；".join(
                (
                    f"{c.law_name} {c.article_no}"
                    if c.status.value == "verified"
                    else "待人工核验"
                )
                for c in r.legal_basis
            )
            doc.add_paragraph(f"法律依据：{basis_text}")
        if status_of:
            status = status_of.get(f"c_{r.id}", "pending")
            doc.add_paragraph(f"处理状态：{_STATUS_CN.get(status, status)}")

    next_idx = 3
    if workbench:
        failed = [c for c in workbench.get("changes", []) if c.get("anchor_status") == "failed"]
        if failed:
            doc.add_heading(f"{_CN_NUM[next_idx]}、锚定失败／待人工确认", level=1)
            for ch in failed:
                doc.add_paragraph(
                    f"· {ch.get('clause') or '未定位'}：{ch.get('reason') or ''}"
                    f"（引用原文：{ch.get('original_text') or '—'}）",
                    style="List Bullet",
                )
            doc.add_paragraph("以上条目原文已变化或无法逐字定位，请人工核对后手动处理。")
            next_idx += 1

    doc.add_heading(f"{_CN_NUM[next_idx]}、缺失条款提示", level=1)
    if not review.missing_clauses:
        doc.add_paragraph("未发现重要条款缺失。")
    for m in review.missing_clauses:
        doc.add_paragraph(
            f"· {m.clause_type}（重要程度：{_LEVEL_CN.get(m.importance.value, '中')}）：{m.note}",
            style="List Bullet",
        )

    next_idx += 1
    doc.add_heading(f"{_CN_NUM.get(next_idx, str(next_idx))}、免责声明", level=1)
    doc.add_paragraph(DISCLAIMER)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 审查报告（Markdown）
# ---------------------------------------------------------------------------
def _md_cell(value: Any) -> str:
    text = str(value if value is not None else "—").strip()
    return text.replace("|", "\\|").replace("\n", " ") or "—"


def export_review_markdown(
    review: ContractReviewResponse, workbench: dict[str, Any] | None = None
) -> str:
    """生成 Markdown 版审查报告，结构与 DOCX 报告保持一致。"""
    lines: list[str] = ["# 合同审查报告", ""]

    status_of: dict[str, str] = {}
    if workbench:
        for ch in workbench.get("changes", []):
            status_of[ch.get("change_id", "")] = ch.get("status", "pending")

    rows: list[tuple[str, Any]] = [
        ("合同名称", review.title),
        ("合同类型", review.contract_type.label),
        ("审查立场", review.stance.label),
        ("整体风险等级", _LEVEL_CN.get(review.overall_risk_level.value, "提示")),
        ("审查方式", "启用法律知识库（RAG）" if review.rag_enabled else "未启用知识库"),
        ("生成模型", review.model_name or "—"),
        ("审查时间", review.created_at),
    ]
    if workbench:
        stats = workbench.get("stats", {})
        rows.append(
            (
                "处理进度",
                f"共 {stats.get('total', 0)} 项，待处理 {stats.get('pending', 0)} 项，"
                f"已采纳 {stats.get('accepted', 0)} 项",
            )
        )

    lines.append("| 项目 | 内容 |")
    lines.append("| --- | --- |")
    lines.extend(f"| {k} | {_md_cell(v)} |" for k, v in rows)
    lines.append("")

    lines.extend(["## 一、整体摘要", "", review.overall_summary or "（无）", ""])

    lines.extend(["## 二、风险明细", ""])
    if not review.risks:
        lines.extend(["未识别到明显风险点。", ""])
    for i, r in enumerate(review.risks, start=1):
        lines.append(f"### {i}. 【{_LEVEL_CN.get(r.risk_level.value, '提示')}】{r.risk_type}")
        lines.append("")
        if r.clause_location:
            lines.append(f"- 条款位置：{r.clause_location}")
        if r.original_text:
            lines.append(f"- 原文片段：{r.original_text}")
        if r.revised_text:
            lines.append(f"- 建议修改为：{r.revised_text}")
        lines.append(f"- 风险说明：{r.description}")
        lines.append(f"- 修改建议：{r.suggestion}")
        if r.suggested_clause:
            lines.append(f"- 建议条款示例：{r.suggested_clause}")
        if r.legal_basis:
            basis_text = "；".join(
                (
                    f"{c.law_name} {c.article_no}"
                    if c.status.value == "verified"
                    else "待人工核验"
                )
                for c in r.legal_basis
            )
            lines.append(f"- 法律依据：{basis_text}")
        if status_of:
            status = status_of.get(f"c_{r.id}", "pending")
            lines.append(f"- 处理状态：{_STATUS_CN.get(status, status)}")
        lines.append("")

    next_idx = 3
    if workbench:
        failed = [c for c in workbench.get("changes", []) if c.get("anchor_status") == "failed"]
        if failed:
            lines.extend([f"## {_CN_NUM[next_idx]}、锚定失败／待人工确认", ""])
            for ch in failed:
                lines.append(
                    f"- {ch.get('clause') or '未定位'}：{ch.get('reason') or ''}"
                    f"（引用原文：{ch.get('original_text') or '—'}）"
                )
            lines.extend(["", "以上条目原文已变化或无法逐字定位，请人工核对后手动处理。", ""])
            next_idx += 1

    lines.extend([f"## {_CN_NUM[next_idx]}、缺失条款提示", ""])
    if not review.missing_clauses:
        lines.append("未发现重要条款缺失。")
    for m in review.missing_clauses:
        lines.append(
            f"- {m.clause_type}（重要程度：{_LEVEL_CN.get(m.importance.value, '中')}）：{m.note}"
        )
    lines.append("")

    next_idx += 1
    lines.extend([f"## {_CN_NUM.get(next_idx, str(next_idx))}、免责声明", "", DISCLAIMER, ""])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# clean 修改版
# ---------------------------------------------------------------------------
def export_clean_docx(review: ContractReviewResponse, workbench: dict[str, Any]) -> bytes:
    """按已采纳补丁生成干净稿；未采纳、已拒绝、已忽略的条目保持原文。"""
    doc = Document()
    _set_cjk_font(doc)
    title = doc.add_heading(review.title or "合同", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"依审查意见修改稿（已采纳 {workbench.get('stats', {}).get('accepted', 0)} 项）")

    blocks = workbench.get("document", {}).get("blocks", [])
    changes = workbench.get("changes", [])
    by_block: dict[str, list[dict[str, Any]]] = {}
    for ch in sort_changes(changes):
        if ch.get("block_id"):
            by_block.setdefault(ch["block_id"], []).append(ch)

    for block in blocks:
        text = apply_patches(block.get("text", ""), by_block.get(block.get("block_id", ""), []))
        if not text.strip():
            continue
        if block.get("heading"):
            p = doc.add_paragraph()
            p.add_run(block["heading"]).bold = True
        doc.add_paragraph(text)

    doc.add_heading("说明", level=1)
    doc.add_paragraph(
        "本稿由系统按已采纳的修改建议自动拼接生成，未采纳或已拒绝的意见未写入正文。"
    )
    doc.add_paragraph(DISCLAIMER)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 修订痕迹版（Word 修订标记）
# ---------------------------------------------------------------------------
def _run_xml(text: str, deleted: bool = False) -> str:
    tag = "delText" if deleted else "t"
    preserve = ' xml:space="preserve"' if text != text.strip() else ""
    return f'<w:r {nsdecls("w")}><w:{tag}{preserve}>{escape(text)}</w:{tag}></w:r>'


def _revision_xml(kind: str, inner: str, date: str) -> str:
    """kind: ins | del。修订 id 需唯一，作者与时间用于 Word 审阅面板。"""
    tag = "w:ins" if kind == "ins" else "w:del"
    return (
        f'<{tag} {nsdecls("w")} w:id="{next(_revision_ids)}" '
        f'w:author="{escape(_REVISION_AUTHOR)}" w:date="{date}">{inner}</{tag}>'
    )


def _tracked_pieces(text: str, changes: list[dict[str, Any]]) -> list[tuple[str, str]]:
    pool = [
        ch
        for ch in changes
        if ch.get("status") in _TRACKED_STATUSES
        and ch.get("patchable")
        and ch.get("start", -1) >= 0
    ]
    pool.sort(key=lambda c: (c.get("start", 0), c.get("end", 0)))
    pieces: list[tuple[str, str]] = []
    cursor = 0
    for ch in pool:
        start, end = ch["start"], ch["end"]
        if start < cursor:
            continue  # 重叠变更：前一条优先，其余可在工作台调整后重新导出
        if start > cursor:
            pieces.append(("text", text[cursor:start]))
        excerpt = text[start:end]
        revised = ch.get("revised_text") or ""
        op = ch.get("op")
        if op == "replace":
            pieces.append(("del", excerpt))
            pieces.append(("ins", revised))
        elif op == "delete":
            pieces.append(("del", excerpt))
        elif op == "insert_before":
            pieces.append(("ins", revised))
            pieces.append(("text", excerpt))
        elif op == "insert_after":
            pieces.append(("text", excerpt))
            pieces.append(("ins", revised))
        elif op in ("rewrite_block", "insert_clause"):
            pieces.append(("del", excerpt))
            pieces.append(("ins", revised))
        else:
            pieces.append(("text", excerpt))
        cursor = end
    if cursor < len(text):
        pieces.append(("text", text[cursor:]))
    return pieces


def export_tracked_docx(review: ContractReviewResponse, workbench: dict[str, Any]) -> bytes:
    """以 Word 修订模式呈现待处理与已采纳的建议，已拒绝/已忽略的保持原文。"""
    doc = Document()
    _set_cjk_font(doc)
    date = _now_w3c()

    title = doc.add_heading(review.title or "合同", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(
        "修订稿：带修订标记的建议改动可直接在 Word 中逐条接受或拒绝；已拒绝与已忽略的意见未标记。"
    )

    blocks = workbench.get("document", {}).get("blocks", [])
    changes = workbench.get("changes", [])
    by_block: dict[str, list[dict[str, Any]]] = {}
    for ch in sort_changes(changes):
        if ch.get("block_id"):
            by_block.setdefault(ch["block_id"], []).append(ch)

    for block in blocks:
        block_changes = by_block.get(block.get("block_id", ""), [])
        if block.get("heading"):
            heading_para = doc.add_paragraph()
            heading_para.add_run(block["heading"]).bold = True
        paragraph = doc.add_paragraph()
        for kind, chunk in _tracked_pieces(block.get("text", ""), block_changes):
            if not chunk:
                continue
            if kind == "text":
                paragraph._p.append(parse_xml(_run_xml(chunk)))
            elif kind == "ins":
                paragraph._p.append(parse_xml(_revision_xml("ins", _run_xml(chunk), date)))
            else:
                paragraph._p.append(
                    parse_xml(_revision_xml("del", _run_xml(chunk, deleted=True), date))
                )

    doc.add_heading("说明", level=1)
    doc.add_paragraph(DISCLAIMER)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
