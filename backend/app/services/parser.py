"""合同解析与条款切分。

支持 DOCX / TXT / PDF（文本层 + 扫描件 OCR）/ 图片（OCR）以及直接粘贴文本。
PDF 读取与渲染使用 PyMuPDF；无文本层的扫描页与图片交给 RapidOCR（ONNX、离线中文）。
切分时保留原文与位置序号，供审查结果原文定位使用。
"""
from __future__ import annotations

import io
import math
import re
import threading
from functools import lru_cache
from pathlib import Path

from ..schemas import ClauseSegment, ContractParseResult

# 走 OCR 的图片格式；PDF 内部渲染页也复用同一 OCR 通道。
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

# RapidOCR 流程内部存在共享状态，并发调用时串行化以保证稳定。
_OCR_LOCK = threading.Lock()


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


@lru_cache(maxsize=1)
def _ocr_engine():
    """惰性初始化并复用 OCR 引擎，避免每次上传都重新加载模型。"""
    try:
        from rapidocr import RapidOCR
    except ImportError as exc:  # pragma: no cover - 依赖未安装
        raise ContractParseError("服务器缺少 OCR 依赖（rapidocr）。") from exc
    try:
        return RapidOCR()
    except Exception as exc:  # pragma: no cover - 模型缺失或损坏
        raise ContractParseError("OCR 引擎初始化失败，请重新运行环境准备脚本。") from exc


def _ocr_image(data: bytes) -> str:
    """对图片字节做 OCR，按阅读顺序（上→下、左→右）拼接识别出的文本行。"""
    with _OCR_LOCK:
        engine = _ocr_engine()
        try:
            result = engine(data)
        except Exception as exc:
            raise ContractParseError("图片 OCR 识别失败，请确认图片未损坏。") from exc

    txts = list(getattr(result, "txts", ()) or ())
    scores = list(getattr(result, "scores", ()) or ())
    boxes = getattr(result, "boxes", None)

    lines: list[str] = []
    if boxes is not None and len(boxes) == len(txts):
        rows: list[tuple[float, float, str]] = []
        for box, txt, score in zip(boxes, txts, scores):
            text = (txt or "").strip()
            if not text or (score is not None and score < 0.3):
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            rows.append((min(ys), min(xs), text))
        rows.sort(key=lambda row: (row[0], row[1]))
        lines = [row[2] for row in rows]
    else:
        lines = [(t or "").strip() for t in txts if (t or "").strip()]
    return "\n".join(lines)


_PAGE_NO_RE = re.compile(
    r"^(第?\s*\d+\s*页([/／]\s*\d+\s*页?)?|[-—–]\s*\d+\s*[-—–]|\d+\s*/\s*\d+)$"
)
_PAGE_KEY_RE = re.compile(r"\d+")
_CLAUSE_START_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千零〇0-9]+[条章节]"
    r"|[（(][一二三四五六七八九十百千零〇0-9]+[）)]"
    r"|[一二三四五六七八九十]+[、.]"
    r"|\d+[.、])"
)


def _strip_repeated_furniture(page_lines: list[list[str]]) -> list[list[str]]:
    """删除 OCR 多页文档中重复出现的页眉/页脚与页码行。

    仅在 OCR 页数 ≥ 3 时启用，且只处理长度较短的行，降低误删正文的风险。
    """
    if len(page_lines) < 3:
        return page_lines
    threshold = max(2, math.ceil(len(page_lines) * 0.6))
    # 页码会随页变化，先把数字归一化再做跨页重复统计。
    counts: dict[str, int] = {}
    for lines in page_lines:
        for line in {_PAGE_KEY_RE.sub("#", x.strip()) for x in lines if x.strip()}:
            counts[line] = counts.get(line, 0) + 1
    repeated = {
        key for key, count in counts.items() if count >= threshold and len(key) <= 30
    }
    cleaned: list[list[str]] = []
    for lines in page_lines:
        kept: list[str] = []
        for line in lines:
            text = line.strip()
            if (
                not text
                or _PAGE_NO_RE.match(text)
                or _PAGE_KEY_RE.sub("#", text) in repeated
            ):
                continue
            kept.append(text)
        cleaned.append(kept)
    return cleaned


def _reflow_ocr_lines(lines: list[str]) -> str:
    """合并被 OCR 拆断的句子；条款/序号标记保持另起一行。

    保守策略：仅当上一行足够长且未以句末标点结束、当前行又不是条款标记时才合并。
    """
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if out:
            prev = out[-1]
            if (
                len(prev) >= 10
                and not re.search(r"[。；！？：]$", prev)
                and not _CLAUSE_START_RE.match(line)
            ):
                sep = " " if (prev[-1].isascii() and line[:1].isascii()) else ""
                out[-1] = prev + sep + line
                continue
        out.append(line)
    return "\n".join(out)


def _read_pdf(data: bytes, max_ocr_pages: int) -> str:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise ContractParseError("服务器缺少 PDF 解析依赖（pymupdf）。") from exc
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ContractParseError("PDF 文件解析失败，文件可能已损坏或加密。") from exc

    if doc.needs_pass and not doc.authenticate(""):
        doc.close()
        raise ContractParseError("PDF 已加密，无法提取文本，请提供未加密文件。")

    # 每页存原生文本（str）或 OCR 原始行（list[str]），循环结束后统一清洗 OCR 页。
    blocks: list[str | list[str]] = []
    ocr_pages = 0
    try:
        for page in doc:
            text = (page.get_text("text") or "").strip()
            if text:
                blocks.append(text)
                continue
            # 无文本层视为扫描页：渲染成图片后 OCR。
            ocr_pages += 1
            if ocr_pages > max_ocr_pages:
                raise ContractParseError(
                    f"该 PDF 为扫描件，需 OCR 的页数超过上限（{max_ocr_pages} 页），"
                    "请拆分后分批上传。"
                )
            pix = page.get_pixmap(dpi=200)
            blocks.append(_ocr_image(pix.tobytes("png")).splitlines())
    finally:
        doc.close()

    # 只对 OCR 页做页眉页脚清洗与断行重排，原生文本页保持原样。
    ocr_positions = [i for i, block in enumerate(blocks) if isinstance(block, list)]
    if ocr_positions:
        cleaned = _strip_repeated_furniture([blocks[i] for i in ocr_positions])  # type: ignore[arg-type]
        for pos, lines in zip(ocr_positions, cleaned):
            blocks[pos] = _reflow_ocr_lines(lines)

    pages = [block for block in blocks if isinstance(block, str) and block.strip()]
    text = "\n".join(pages).strip()
    if not text:
        raise ContractParseError(
            "未能从 PDF 中提取到文本，OCR 也未识别出内容，请确认文件清晰、方向正确。"
        )
    return text


def _read_image(data: bytes) -> str:
    text = _reflow_ocr_lines(_ocr_image(data).splitlines()).strip()
    if not text:
        raise ContractParseError("未能从图片中识别出文字，请确认图片清晰、方向正确。")
    return text


def read_file(
    filename: str, data: bytes, max_bytes: int, max_ocr_pages: int = 50
) -> str:
    """按扩展名读取文件内容为纯文本，并执行大小/空文件校验。

    扫描版 PDF 与图片会走 OCR；扫描页数超过 ``max_ocr_pages`` 时直接报错，
    避免少量误传的巨型扫描件长时间占用 CPU。
    """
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
        text = _read_pdf(data, max_ocr_pages)
    elif ext == ".txt":
        text = _decode_text(data)
    elif ext in _IMAGE_EXTS:
        text = _read_image(data)
    else:
        raise ContractParseError(
            f"不支持的文件类型 {ext or '(无扩展名)'}，支持 DOCX、PDF、TXT 及常见图片格式。"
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