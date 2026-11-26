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
_ARTICLE_RE = re.compile(rf"^\s*(第[{_CN_NUM}]+条)\s*(.*)$")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s*(.+?)\s*$")


def _slug(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def parse_markdown_law(
    text: str,
    law_name: str,
    source_url: str = "",
) -> list[LawChunk]:
    """解析单部法律的 Markdown 文本为条文分块列表。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    chunks: list[LawChunk] = []
    chapter = ""
    current_no: str | None = None
    current_buf: list[str] = []

    def flush() -> None:
        nonlocal current_no, current_buf
        if current_no and current_buf:
            body = "\n".join(l for l in current_buf if l.strip()).strip()
            if body:
                full = f"{current_no} {body}".strip()
                chunks.append(
                    LawChunk(
                        law_name=law_name,
                        chapter=chapter,
                        article_no=current_no,
                        text=full,
                        source_url=source_url,
                        source_id=f"{_slug(law_name)}-{len(chunks) + 1:05d}",
                    )
                )
        current_no = None
        current_buf = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            title = heading.group(1).strip()
            if _CHAPTER_RE.match(title):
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
        # 条文之前的序言/目录等内容忽略

    flush()
    return chunks


def parse_plain_law(
    text: str,
    law_name: str,
    source_url: str = "",
    chapter: str = "",
) -> list[LawChunk]:
    """解析纯文本法律（无 Markdown 标题），按“第X条”切分。"""
    return parse_markdown_law(text, law_name=law_name, source_url=source_url)


def dedupe(chunks: list[LawChunk]) -> list[LawChunk]:
    """按 (法律名称, 条文编号, 正文前 40 字) 去重并重新编号。"""
    seen: set[str] = set()
    out: list[LawChunk] = []
    for c in chunks:
        key = f"{c.law_name}|{c.article_no}|{c.text[:40]}"
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    for i, c in enumerate(out, start=1):
        c.source_id = f"{_slug(c.law_name)}-{i:05d}"
    return out