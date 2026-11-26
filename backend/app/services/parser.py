"""合同解析与条款切分。

支持 DOCX / PDF（仅可提取文本）/ TXT 以及直接粘贴文本。
切分时保留原文与位置序号，供审查结果原文定位使用。
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from ..schemas import ClauseSegment, ContractParseResult


class ContractParseError(Exception):
    """解析失败时抛出，携带可直接展示给用户的中文提示。"""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


# 条款标题正则：第X条 / 一、 / （一） / 1. 等
_ARTICLE_HEAD_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百零〇0-9]+条"
    r"|[一二三四五六七八九十]+[、.．]"
    r"|（[一二三四五六七八九十]+）"
    r"|[（(][0-9]+[)）]"
    r"|[0-9]+[、.．]\s*\S)"
)


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ContractParseError("文本编码无法识别，请另存为 UTF-8 编码的 TXT 后重试。")


def _read_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise ContractParseError("服务器缺少 DOCX 解析依赖（python-docx）。") from exc
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise ContractParseError("DOCX 文件解析失败，文件可能已损坏或格式异常。") from exc
    parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise ContractParseError("服务器缺少 PDF 解析依赖（pypdf）。") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ContractParseError("PDF 文件解析失败，文件可能已损坏或加密。") from exc
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ContractParseError("PDF 已加密，无法提取文本，请提供未加密文件。") from exc
    pages: list[str] = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    text = "\n".join(pages).strip()
    if not text:
        raise ContractParseError(
            "未能从 PDF 中提取到文本，可能是扫描件或图片型 PDF。本期仅支持可提取文本的 PDF，"
            "请改用文本型 PDF、DOCX 或 TXT。"
        )
    return text


def read_file(filename: str, data: bytes, max_bytes: int) -> str:
    """按扩展名读取文件内容为纯文本，并执行大小/空文件校验。"""
    if not data:
        raise ContractParseError("文件内容为空，请选择有效文件。")
    if len(data) > max_bytes:
        raise ContractParseError(
            f"文件超过大小限制（{max_bytes // (1024 * 1024)}MB），请压缩后重试。"
        )
    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        text = _read_docx(data)
    elif ext == ".pdf":
        text = _read_pdf(data)
    elif ext == ".txt":
        text = _decode_text(data)
    else:
        raise ContractParseError(
            f"不支持的文件类型 {ext or '(无扩展名)'}，仅支持 DOCX、PDF、TXT。"
        )
    if not text or not text.strip():
        raise ContractParseError("未能从文件中提取到任何正文内容。")
    return text


def split_clauses(text: str) -> list[ClauseSegment]:
    """将正文切分为条款/段落，保留原文与位置序号。

    只要正文中出现“第X条”“一、”“（一）”“1.”等条款标题，就逐行按标题切分；
    若完全没有标题，则按自然段切分（过长段落再按句切分）。
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    lines = [ln.rstrip() for ln in normalized.split("\n")]

    has_article_head = any(_ARTICLE_HEAD_RE.match(ln) for ln in lines if ln.strip())
    segments: list[ClauseSegment] = []

    if has_article_head:
        current: list[str] = []
        current_head = ""

        def flush() -> None:
            nonlocal current, current_head
            body = "\n".join(l for l in current if l.strip()).strip()
            if body:
                segments.append(
                    ClauseSegment(index=len(segments) + 1, text=body, heading=current_head)
                )
            current = []
            current_head = ""

        for line in lines:
            if not line.strip():
                continue
            if _ARTICLE_HEAD_RE.match(line):
                flush()
                current_head = line.strip()[:40]
                current = [line]
            else:
                current.append(line)
        flush()
        return segments

    # 无条款标题：按自然段切分
    paragraphs: list[str] = []
    buf: list[str] = []
    for line in lines:
        if not line.strip():
            if buf:
                paragraphs.append("\n".join(buf).strip())
                buf = []
            continue
        buf.append(line)
    if buf:
        paragraphs.append("\n".join(buf).strip())

    for para in paragraphs:
        if len(para) <= 800:
            segments.append(ClauseSegment(index=len(segments) + 1, text=para, heading=""))
        else:
            sentences = re.split(r"(?<=[。！？；])", para)
            chunk = ""
            for s in sentences:
                if len(chunk) + len(s) > 500 and chunk:
                    segments.append(
                        ClauseSegment(index=len(segments) + 1, text=chunk.strip(), heading="")
                    )
                    chunk = ""
                chunk += s
            if chunk.strip():
                segments.append(
                    ClauseSegment(index=len(segments) + 1, text=chunk.strip(), heading="")
                )
    return segments


def parse_text(text: str, max_length: int) -> ContractParseResult:
    """解析粘贴文本。"""
    if not text or not text.strip():
        raise ContractParseError("合同文本为空，请粘贴或上传合同内容。")
    if len(text) > max_length:
        raise ContractParseError(
            f"合同文本超过长度限制（{max_length} 字符），请精简后重试。"
        )
    clauses = split_clauses(text)
    warnings: list[str] = []
    if len(clauses) <= 1:
        warnings.append("未能识别到清晰的条款结构，已按段落整体切分，原文定位可能不够精确。")
    return ContractParseResult(
        raw_text=text.strip(),
        clauses=clauses,
        char_count=len(text.strip()),
        warnings=warnings,
    )