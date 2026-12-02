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
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..schemas import ClauseSegment, ContractParseResult

# 走 OCR 的图片格式；PDF 内部渲染页也复用同一 OCR 通道。
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

# RapidOCR 流程内部存在共享状态，并发调用时串行化以保证稳定。
_OCR_LOCK = threading.Lock()


@dataclass(frozen=True)
class OcrLine:
    """单行 OCR 结果及其版面坐标，坐标单位与 OCR 输入图像一致。"""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float | None = None
    raw_text: str = ""


class OcrText(str):
    """保持 str 契约的 OCR 文本，附带版面信息供后续清洗使用。"""

    lines: list[OcrLine]
    page_height: float
    low_conf_ratio: float

    def __new__(
        cls,
        text: str,
        *,
        lines: list[OcrLine],
        page_height: float,
        low_conf_ratio: float,
    ) -> "OcrText":
        obj = super().__new__(cls, text)
        obj.lines = lines
        obj.page_height = page_height
        obj.low_conf_ratio = low_conf_ratio
        return obj


def _lines_of(text: str) -> list[OcrLine]:
    """取 OCR 行信息；普通 str（含测试中的 monkeypatch）回退到无坐标行。"""
    if isinstance(text, OcrText):
        return text.lines
    return [
        OcrLine(s.strip(), 0.0, float(i), 0.0, float(i), None)
        for i, s in enumerate(text.splitlines())
        if s.strip()
    ]


# 字符形态定点归一化：仅处理 OCR 常见的全角标点与全角数字。
# 不做 NFKC 全量归一化，避免改变金额、条款引用等原文语义。
_PUNCT_MAP = str.maketrans({
    "，": ",", "：": ":", "（": "(", "）": ")", "；": ";",
    "！": "!", "？": "?", "．": ".", "￥": "¥", "﹀": "¥",
    "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
    "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
})


def _canonical(text: str) -> str:
    """把 OCR 输出中的全角标点与数字归一化为半角形态。"""
    return text.translate(_PUNCT_MAP)


def _line_clause_no(text: str) -> int | None:
    """从条款标题中提取序号，用于判断阅读顺序是否正确。"""
    match = re.match(r"^\s*第\s*([一二三四五六七八九十百0-9]+)\s*条", text)
    if not match:
        return None
    token = match.group(1)
    if token.isdigit():
        return int(token)
    digits = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
    if token in digits:
        return digits[token]
    if token == "十":
        return 10
    if "十" in token:
        left, _, right = token.partition("十")
        return digits.get(left, 1) * 10 + (digits.get(right, 0) if right else 0)
    return None


def _order_rotated_rows(rows: list[tuple]) -> list[tuple]:
    """整页旋转 90° 时按 x 坐标还原阅读顺序。

    旋转方向无法从 RapidOCR 标准化后的框顶点可靠读取，改用标题位置与
    条款序号递增性判别：合同标题应位于首部，条款序号应递增。
    """
    asc = sorted(rows, key=lambda row: (row[1], row[0]))
    desc = sorted(rows, key=lambda row: (-row[1], row[0]))

    def quality(order: list[tuple]) -> int:
        score = 0
        for i, row in enumerate(order[:4]):
            if _TITLE_LINE_RE.match(row[4]):
                score += 10 - 2 * i
        nums = [n for row in order if (n := _line_clause_no(row[4])) is not None]
        if nums:
            score += 5 if nums == sorted(nums) else -5
        return score

    return asc if quality(asc) >= quality(desc) else desc


def _order_rows_by_layout(rows: list[tuple]) -> list[tuple]:
    """按版面还原阅读顺序：先判整页旋转，再判双栏，最后退回 y/x 排序。"""
    if len(rows) < 4:
        return sorted(rows, key=lambda row: (row[0], row[1]))

    ratios = sorted(
        (row[2] - row[1]) / max(1.0, row[3] - row[0]) for row in rows
    )
    if ratios[len(ratios) // 2] < 1.0:
        return _order_rotated_rows(rows)

    xs = sorted(row[1] for row in rows)
    gaps = [(xs[i + 1] - xs[i], i) for i in range(len(xs) - 1)]
    if not gaps:
        return sorted(rows, key=lambda row: (row[0], row[1]))
    gap, idx = max(gaps)
    page_width = max(row[2] for row in rows) - min(row[1] for row in rows)
    # 栏间空隙必须显著，且两侧都要有足够行数，避免把居中的标题误判为分栏。
    if gap < page_width * 0.20:
        return sorted(rows, key=lambda row: (row[0], row[1]))
    split = (xs[idx] + xs[idx + 1]) / 2
    left = [row for row in rows if row[1] < split]
    right = [row for row in rows if row[1] >= split]
    if len(left) < 3 or len(right) < 3:
        return sorted(rows, key=lambda row: (row[0], row[1]))

    # 确认为双栏后，横跨两栏的标题与说明行提到最前，再按栏内 y 排序拼接。
    margin = page_width * 0.05
    spanning = [
        row for row in rows
        if row[1] < split - margin and row[2] > split + margin
    ]
    span_ids = {id(row) for row in spanning}
    body = [row for row in rows if id(row) not in span_ids]
    left_body = [row for row in body if row[1] < split]
    right_body = [row for row in body if row[1] >= split]
    return (
        sorted(spanning, key=lambda row: (row[0], row[1]))
        + sorted(left_body, key=lambda row: (row[0], row[1]))
        + sorted(right_body, key=lambda row: (row[0], row[1]))
    )


class ContractParseError(Exception):
    """解析失败时抛出，携带可直接展示给用户的中文提示。"""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


# 条款标题分级：一级为“第X条/一、/（一）”，二级为“1.1/(1)/1.”。
_LEVEL1_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千零〇0-9]+条"
    r"|[一二三四五六七八九十]+[、.]"
    r"|（[一二三四五六七八九十]+）)"
)
_LEVEL2_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)+\s*"
    r"|[（(]\d+[)）]"
    r"|\d+[、.．]\s)"
)
# 保留旧名称作为兼容别名，避免外部 import 失效。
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


def _ocr_image(data: bytes) -> OcrText:
    """对图片字节做 OCR，按阅读顺序（上→下、左→右）拼接识别出的文本行。

    返回值仍可当作普通 str 使用，同时保留每行的检测框坐标与置信度，
    供按版面位置剔除页眉页脚、还原段落结构使用。
    """
    with _OCR_LOCK:
        engine = _ocr_engine()
        try:
            result = engine(data)
        except Exception as exc:
            raise ContractParseError("图片 OCR 识别失败，请确认图片未损坏。") from exc

    txts = list(getattr(result, "txts", ()) or ())
    scores = list(getattr(result, "scores", ()) or ())
    boxes = getattr(result, "boxes", None)

    rows: list[tuple[float, float, float, float, str, float | None, str]] = []
    if boxes is not None and len(boxes) == len(txts):
        for box, txt, score in zip(boxes, txts, scores):
            raw = (txt or "").strip()
            text = _canonical(raw)
            if not text or (score is not None and score < 0.3):
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            rows.append((min(ys), min(xs), max(xs), max(ys), text, score, raw))
    else:
        # 引擎版本差异导致 boxes 缺失时，以行序号作伪坐标，区域判断会自动失效。
        for i, txt in enumerate(txts):
            raw = (txt or "").strip()
            text = _canonical(raw)
            score = scores[i] if i < len(scores) else None
            if not text or (score is not None and score < 0.3):
                continue
            rows.append((float(i), 0.0, 0.0, float(i), text, score, raw))

    rows = _order_rows_by_layout(rows)
    lines = [
        OcrLine(row[4], row[1], row[0], row[2], row[3], row[5], row[6])
        for row in rows
    ]
    height = max((line.y1 for line in lines), default=0.0) or 1.0
    low = [line for line in lines if line.score is not None and line.score < 0.6]
    return OcrText(
        "\n".join(line.text for line in lines),
        lines=lines,
        page_height=height,
        low_conf_ratio=len(low) / len(lines) if lines else 0.0,
    )


_PAGE_NO_RE = re.compile(
    r"^(第?\s*\d+\s*页([/／]\s*\d+\s*页?)?"
    r"|[-—–]\s*\d+\s*[-—–]"
    r"|\d+\s*/\s*\d+"
    r"|[Pp][Aa][Gg][Ee]\s*\d+\s*(?:[Oo][Ff]|/)\s*\d+"
    r"|第?\s*[一二三四五六七八九十]+\s*页)$"
)
_PAGE_KEY_RE = re.compile(r"\d+")

# 页眉页脚区域与版面清洗规则。区域判断只作粗筛，必须配合内容判定，
# 避免误删恰好位于页面顶部的合同首部信息。
_ZONE_FRACTION = 0.08
_HEADER_MARK_RE = re.compile(r"合同编号|协议编号|No\.|编号\s*[:：]")
_COMPANY_RE = re.compile(r"[\u4e00-\u9fa5]{2,12}(?:有限责任公司|有限公司|集团|事务所)")
_COMPANY_ONLY_RE = re.compile(
    r"^\s*[\u4e00-\u9fa5]{2,12}(?:有限责任公司|有限公司|集团|事务所)\s*$"
)
_KEEP_HEADER_RE = re.compile(
    r"甲方|乙方|丙方|丁方|签订日期|签署日期|签订地点|鉴于|依据《|本合同|本协议"
)

_CLAUSE_START_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千零〇0-9]+[条章节]"
    r"|[（(][一二三四五六七八九十百千零〇0-9]+[）)]"
    r"|[一二三四五六七八九十]+[、.]"
    r"|\d+[.、])"
)

# 结构性行判定：区分“当前行应另起一行”与“上一行不可吸并下一行”。
_CLAUSE_TITLE_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千零〇0-9]+[条章节]"
    r"|[（(][一二三四五六七八九十百千零〇0-9]+[）)]"
    r"|[一二三四五六七八九十]+[、.])"
)
_TITLE_LINE_RE = re.compile(
    r"^\s*[\u4e00-\u9fa5A-Za-z0-9（）()]{2,30}(合同|协议|协议书)\s*$"
)
_SIGNATURE_RE = re.compile(r"盖章|签字|签章|以下无正文|法定代表人|授权代表")
_TAIL_COLON_RE = re.compile(r"[:：]\s*$")
_STRUCTURE_LINE_RE = re.compile(
    r"^\s*(甲方|乙方|丙方|丁方|法定代表人|授权代表|委托代理人"
    r"|签订地点|签订日期|签署日期|签署地点|合同编号|协议编号"
    r"|鉴于|依据《|本合同|本协议)"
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


def _strip_page_furniture(
    page_lines: list[list[OcrLine]],
) -> tuple[list[list[OcrLine]], list[str], list[int]]:
    """按版面位置与内容特征剔除页眉页脚与页码。

    区域判断只作粗筛，命中内容特征才剔除；带当事人、签订信息等标签的行
    即使位于页眉区也保留，避免误删合同首部。
    """
    clean_pages: list[list[OcrLine]] = []
    headers: list[str] = []
    page_numbers: list[int] = []

    for lines in page_lines:
        height = max((line.y1 for line in lines), default=0.0) or 1.0
        h_cut = height * _ZONE_FRACTION
        f_cut = height * (1 - _ZONE_FRACTION)
        has_coord = height > 1.0
        body: list[OcrLine] = []

        for line in lines:
            text = line.text.strip()
            if not text:
                continue
            if _PAGE_NO_RE.match(text):
                number = _PAGE_KEY_RE.search(text)
                if number:
                    page_numbers.append(int(number.group(0)))
                continue

            in_header = has_coord and line.y1 <= h_cut
            in_footer = has_coord and line.y0 >= f_cut
            if (in_header or in_footer) and not _KEEP_HEADER_RE.search(text):
                is_furniture = bool(
                    _HEADER_MARK_RE.search(text)
                    or _COMPANY_ONLY_RE.match(text)
                    or (_COMPANY_RE.search(text) and ("合同" in text or "协议" in text))
                )
                if is_furniture:
                    if in_header:
                        headers.append(text)
                    continue
            body.append(line)

        clean_pages.append(body)
    return clean_pages, headers, page_numbers


def _ocr_warnings(
    headers: list[str],
    page_numbers: list[int],
    low_conf_ratios: list[float],
    body_text: str,
) -> list[str]:
    """生成 OCR 层面的提示，与正文分离，措辞统一为人工核对建议。"""
    warnings: list[str] = []
    if page_numbers and any(
        later != earlier + 1
        for earlier, later in zip(page_numbers, page_numbers[1:])
    ):
        warnings.append(
            "扫描件页码不连续：第 %d 页之后为第 %d 页，请人工核对。"
            % (page_numbers[0], page_numbers[1])
        )

    header_names = [
        match.group(0)
        for text in headers
        for match in [_COMPANY_RE.search(text)]
        if match
    ]
    body_names = {match.group(0) for match in _COMPANY_RE.finditer(body_text)}
    if header_names and body_names and all(name not in body_names for name in header_names):
        warnings.append(
            "页眉公司名（%s）与正文当事人不一致，请人工核对。" % header_names[0]
        )

    if low_conf_ratios and max(low_conf_ratios) > 0.10:
        warnings.append("OCR 识别存在较多低置信度文本行，建议对关键金额与日期人工复核。")
    return warnings


def _is_structure_line(line: str) -> bool:
    """当前行是标题、当事人信息、签署栏或标签行，应独立成行。"""
    return bool(
        _STRUCTURE_LINE_RE.match(line)
        or _CLAUSE_TITLE_RE.match(line)
        or _TITLE_LINE_RE.match(line)
        or _SIGNATURE_RE.search(line)
        or _TAIL_COLON_RE.search(line)
    )


def _blocks_following_merge(prev: str) -> bool:
    """上一行是标题、签署栏或标签收尾行，不应吸并下一行。"""
    return bool(
        _CLAUSE_TITLE_RE.match(prev)
        or _TITLE_LINE_RE.match(prev)
        or _SIGNATURE_RE.search(prev)
        or _TAIL_COLON_RE.search(prev)
    )


def _reflow_ocr_lines(lines: list[str]) -> str:
    """合并被 OCR 拆断的句子，同时保留合同标题与结构性行的边界。

    仅当上一行足够长、未以句末标点结束、上一行不阻断合并、且当前行不是
    结构性行时才合并，避免把首部信息、条款标题和签署栏压成一整行。
    """
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if out:
            prev = out[-1]
            if (
                not _blocks_following_merge(prev)
                and not _is_structure_line(line)
                and len(prev) >= 10
                and not re.search(r"[。；！？：]$", prev)
            ):
                sep = " " if (prev[-1].isascii() and line[:1].isascii()) else ""
                out[-1] = prev + sep + line
                continue
        out.append(line)
    return "\n".join(out)


def _read_pdf(
    data: bytes, max_ocr_pages: int, warnings_out: list[str] | None = None
) -> str:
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

    # 每页存原生文本（str）或 OCR 结果（OcrText），循环结束后统一清洗 OCR 页。
    blocks: list[str | OcrText] = []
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
            blocks.append(_ocr_image(pix.tobytes("png")))
    finally:
        doc.close()

    headers: list[str] = []
    page_numbers: list[int] = []
    low_ratios: list[float] = []
    ocr_positions = [i for i, block in enumerate(blocks) if isinstance(block, OcrText)]
    if ocr_positions:
        page_lines = [_lines_of(blocks[i]) for i in ocr_positions]  # type: ignore[arg-type]
        cleaned, headers, page_numbers = _strip_page_furniture(page_lines)
        low_ratios = [
            blocks[i].low_conf_ratio for i in ocr_positions  # type: ignore[union-attr]
        ]
        # 跨页重复行兜底，保留原有 ≥3 页策略。
        deduped = _strip_repeated_furniture(
            [[line.text for line in page] for page in cleaned]
        )
        for pos, lines in zip(ocr_positions, deduped):
            blocks[pos] = _reflow_ocr_lines(lines)

    pages = [block for block in blocks if isinstance(block, str) and block.strip()]
    text = "\n".join(pages).strip()
    if not text:
        raise ContractParseError(
            "未能从 PDF 中提取到文本，OCR 也未识别出内容，请确认文件清晰、方向正确。"
        )
    if ocr_positions and warnings_out is not None:
        warnings_out.extend(_ocr_warnings(headers, page_numbers, low_ratios, text))
    return text


def _image_frames(data: bytes) -> list[bytes]:
    """把多帧图片（常见为多页 TIFF）拆成单帧 PNG 字节。

    Pillow 缺失或拆帧失败时退回原字节，由 OCR 引擎按单帧处理。
    """
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow 为 OCR 间接依赖
        return [data]
    try:
        with Image.open(io.BytesIO(data)) as image:
            count = getattr(image, "n_frames", 1)
            if count <= 1:
                return [data]
            frames: list[bytes] = []
            for index in range(count):
                image.seek(index)
                buf = io.BytesIO()
                image.convert("RGB").save(buf, format="PNG")
                frames.append(buf.getvalue())
            return frames
    except Exception:
        return [data]


def _read_image(data: bytes, warnings_out: list[str] | None = None) -> str:
    frames = _image_frames(data)
    page_lines: list[list[OcrLine]] = []
    low_ratios: list[float] = []
    for frame in frames:
        ocr = _ocr_image(frame)
        page_lines.append(_lines_of(ocr))
        low_ratios.append(
            ocr.low_conf_ratio if isinstance(ocr, OcrText) else 0.0
        )

    cleaned, headers, page_numbers = _strip_page_furniture(page_lines)
    deduped = _strip_repeated_furniture(
        [[line.text for line in page] for page in cleaned]
    )
    pages = [_reflow_ocr_lines(page).strip() for page in deduped]
    text = "\n".join(page for page in pages if page).strip()
    if not text:
        raise ContractParseError("未能从图片中识别出文字，请确认图片清晰、方向正确。")
    if warnings_out is not None:
        warnings_out.extend(_ocr_warnings(headers, page_numbers, low_ratios, text))
    return text


def read_file(
    filename: str,
    data: bytes,
    max_bytes: int,
    max_ocr_pages: int = 50,
    warnings_out: list[str] | None = None,
) -> str:
    """按扩展名读取文件内容为纯文本，并执行大小/空文件校验。

    扫描版 PDF 与图片会走 OCR；扫描页数超过 ``max_ocr_pages`` 时直接报错，
    避免少量误传的巨型扫描件长时间占用 CPU。OCR 层面的提示写入
    ``warnings_out``，与正文分离。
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
        text = _read_pdf(data, max_ocr_pages, warnings_out)
    elif ext == ".txt":
        text = _decode_text(data)
    elif ext in _IMAGE_EXTS:
        text = _read_image(data, warnings_out)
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

    has_article_head = any(
        _LEVEL1_RE.match(ln) or _LEVEL2_RE.match(ln) for ln in lines if ln.strip()
    )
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
            if _LEVEL1_RE.match(line):
                flush()
                current_head = line.strip()
                # 标题异常过长说明仍是错误合并，回退到正则匹配到的标题标记。
                if len(current_head) > 40:
                    marker = _LEVEL1_RE.match(line).group(0)
                    current_head = marker + line[len(marker):].strip()[:10] + "…"
                current = [line]
            else:
                # 二级编号归入当前一级条款，不单独切段。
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


def parse_text(
    text: str, max_length: int, *, extra_warnings: list[str] | None = None
) -> ContractParseResult:
    """解析粘贴文本。"""
    if not text or not text.strip():
        raise ContractParseError("合同文本为空，请粘贴或上传合同内容。")
    if len(text) > max_length:
        raise ContractParseError(
            f"合同文本超过长度限制（{max_length} 字符），请精简后重试。"
        )
    clauses = split_clauses(text)
    warnings: list[str] = list(extra_warnings or [])
    if len(clauses) <= 1:
        warnings.append("未能识别到清晰的条款结构，已按段落整体切分，原文定位可能不够精确。")
    return ContractParseResult(
        raw_text=text.strip(),
        clauses=clauses,
        char_count=len(text.strip()),
        warnings=warnings,
    )