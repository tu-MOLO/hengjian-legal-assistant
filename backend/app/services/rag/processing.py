"""法律文本清洗与条文切分。

优先按“法律名称—章节—条文”切分，保留法律名称、章节、条文编号、正文与来源地址。
来源未提供的信息不自行编造（缺失字段留空）。
"""
from __future__ import annotations

import hashlib
import re

from ...schemas import LawChunk

_CN_NUM = "一二三四五六七八九十百千零〇两0-9"
_CHAPTER_RE = re.compile(rf"^\s*(第[{_CN_NUM}]+(?:分编|编|章|节|部分))\s*(.*)$")
_SECTION_RE = re.compile(r"^\s*([一二三四五六七八九十]+、.+)$")
_ARTICLE_RE = re.compile(rf"^\s*(第[{_CN_NUM}]+条(?:之[{_CN_NUM}]+)?)\s*(.*)$")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s*(.+?)\s*$")
_DATE_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_INFO_END = "<!-- INFO END -->"

MAX_ARTICLE_CHARS = 600

_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_UNITS = {"十": 10, "百": 100, "千": 1000}


def _slug(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def cn_to_int(text: str) -> int:
    """把中文条号转为整数，支持 十/百/千 与 零〇两。"""
    s = (text or "").split("之")[0]
    if s.isdigit():
        return int(s)
    total = 0
    number = 0
    for ch in s:
        if ch in _DIGITS:
            number = _DIGITS[ch]
        elif ch in _UNITS:
            unit = _UNITS[ch]
            if number == 0:
                number = 1
            total += number * unit
            number = 0
    return total + number


def article_number(article_no: str) -> int:
    m = re.search(rf"第([{_CN_NUM}]+)条", article_no or "")
    return cn_to_int(m.group(1)) if m else 0


def _date(text: str) -> str:
    m = _DATE_RE.search(text or "")
    if not m:
        return ""
    year, month, day = (int(x) for x in m.groups())
    return f"{year:04d}-{month:02d}-{day:02d}"


def extract_valid_from(text: str) -> str:
    """从正文头部的“施行”行提取施行日期。"""
    head = (text or "").split(_INFO_END)[0]
    for line in head.splitlines():
        if "施行" in line:
            value = _date(line)
            if value:
                return value
    return ""


def _split_long(chunk: LawChunk, max_chars: int) -> list[LawChunk]:
    """超长条文拆为款级子块，父条保留完整正文供回填。"""
    if max_chars <= 0 or len(chunk.text) <= max_chars:
        return [chunk]
    parts = [p.strip() for p in chunk.text.split("\n") if p.strip()]
    if len(parts) <= 1:
        raw = parts[0] if parts else chunk.text
        parts = [p.strip() + "。" for p in raw.split("。") if p.strip()]
    blocks: list[str] = []
    buf: list[str] = []
    for part in parts:
        candidate = "\n".join(buf + [part])
        if buf and len(candidate) > max_chars:
            blocks.append("\n".join(buf))
            buf = [part]
        else:
            buf.append(part)
    if buf:
        blocks.append("\n".join(buf))
    if len(blocks) <= 1:
        return [chunk]
    out = [chunk.model_copy(update={"chunk_type": "article", "parent_id": ""})]
    for index, block in enumerate(blocks, start=1):
        out.append(
            chunk.model_copy(
                update={
                    "source_id": f"{chunk.source_id}-p{index:02d}",
                    "text": f"{chunk.article_no} {block}",
                    "chunk_type": "paragraph",
                    "parent_id": chunk.source_id,
                }
            )
        )
    return out


def parse_markdown_law(
    text: str,
    law_name: str,
    source_url: str = "",
    *,
    law_id: str = "",
    division: str = "",
    level: str = "",
    category: str = "",
    version: str = "",
    publish: str = "",
    valid_from: str = "",
    valid_to: str = "2099-12-31",
    in_force: bool = True,
    region: str = "",
    max_article_chars: int = MAX_ARTICLE_CHARS,
) -> list[LawChunk]:
    """解析单部法律的 Markdown 文本为条文分块列表。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    chunks: list[LawChunk] = []
    chapter = ""
    current_no: str | None = None
    current_buf: list[str] = []
    seq = 0
    base_id = law_id or _slug(law_name)
    sid_prefix = f"{base_id}-{_slug(division)[:4]}" if division else base_id

    def flush() -> None:
        nonlocal current_no, current_buf, seq
        if current_no and current_buf:
            body = "\n".join(line for line in current_buf if line.strip()).strip()
            if body:
                seq += 1
                parent_id = f"{sid_prefix}-{seq:05d}"
                chunk = LawChunk(
                    law_id=base_id,
                    law_name=law_name,
                    division=division,
                    level=level,
                    category=category,
                    version=version,
                    publish=publish,
                    valid_from=valid_from,
                    valid_to=valid_to,
                    in_force=in_force,
                    region=region,
                    chapter=chapter,
                    article_no=current_no,
                    article_num=article_number(current_no),
                    text=f"{current_no} {body}".strip(),
                    source_url=source_url,
                    source_id=parent_id,
                )
                chunks.extend(_split_long(chunk, max_article_chars))
        current_no = None
        current_buf = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            title = heading.group(1).strip()
            if _CHAPTER_RE.match(title) or _SECTION_RE.match(title):
                flush()
                chapter = title
            continue
        article = _ARTICLE_RE.match(line)
        if article:
            flush()
            current_no = article.group(1)
            rest = article.group(2).strip()
            current_buf = [rest] if rest else []
            continue
        if _CHAPTER_RE.match(line):
            flush()
            chapter = line
            continue
        if current_no is not None:
            current_buf.append(line)

    flush()
    return chunks


def parse_plain_law(
    text: str,
    law_name: str,
    source_url: str = "",
    chapter: str = "",
    **kwargs,
) -> list[LawChunk]:
    """解析纯文本法律（无 Markdown 标题），按“第X条”切分。"""
    return parse_markdown_law(text, law_name=law_name, source_url=source_url, **kwargs)


def dedupe(chunks: list[LawChunk]) -> list[LawChunk]:
    """按 (法律, 分块来源, 条文编号, 正文前 40 字) 去重，并保证 source_id 唯一。"""
    seen: set[str] = set()
    out: list[LawChunk] = []
    for c in chunks:
        key = f"{c.law_id}|{c.source_id}|{c.article_no}|{c.text[:40]}"
        if key in seen:
            continue
        seen.add(key)
        if not c.source_id:
            c.source_id = f"{_slug(c.law_name)}-{len(out) + 1:05d}"
        out.append(c)

    used: set[str] = set()
    for c in out:
        if c.source_id in used:
            base = c.source_id
            suffix = 2
            while f"{base}-{suffix}" in used:
                suffix += 1
            c.source_id = f"{base}-{suffix}"
        used.add(c.source_id)
    return out