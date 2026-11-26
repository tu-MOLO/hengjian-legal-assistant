"""审查结果 DOCX 导出。"""
from __future__ import annotations

import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

from ..schemas import ContractReviewResponse
from .prompts import DISCLAIMER

_LEVEL_CN = {"high": "高", "medium": "中", "low": "低", "info": "提示"}


def _set_cjk_font(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")


def export_review_docx(review: ContractReviewResponse) -> bytes:
    doc = Document()
    _set_cjk_font(doc)

    title = doc.add_heading("合同审查报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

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
        run = p.add_run(
            f"{i}. 【{_LEVEL_CN.get(r.risk_level.value, '提示')}】{r.risk_type}"
        )
        run.bold = True
        doc.add_paragraph(f"条款位置：{r.clause_location or '—'}")
        if r.original_text:
            doc.add_paragraph(f"原文片段：{r.original_text}")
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

    doc.add_heading("三、缺失条款提示", level=1)
    if not review.missing_clauses:
        doc.add_paragraph("未发现重要条款缺失。")
    for m in review.missing_clauses:
        doc.add_paragraph(
            f"· {m.clause_type}（重要程度：{_LEVEL_CN.get(m.importance.value, '中')}）：{m.note}",
            style="List Bullet",
        )

    doc.add_heading("四、免责声明", level=1)
    doc.add_paragraph(DISCLAIMER)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()