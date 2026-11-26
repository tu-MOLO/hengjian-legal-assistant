"""法律条文清洗与切分测试。"""
from __future__ import annotations

from app.services.rag.processing import dedupe, parse_markdown_law

MD = """# 中华人民共和国某法

# 合同编

<!-- INFO END -->

## 第一分编 通则

### 第一章 一般规定

第一条 为了规范合同关系，制定本法。

第二条 合同是民事主体之间设立、变更、终止民事法律关系的协议。

（一）当事人的姓名或者名称和住所；

（二）标的；

### 第二章 合同的订立

第三条 当事人订立合同，可以采用书面形式。
"""


def test_parse_markdown_law_splits_articles_and_chapters():
    chunks = parse_markdown_law(MD, "中华人民共和国某法·合同编", "http://test")
    assert len(chunks) == 3
    assert chunks[0].article_no == "第一条"
    assert chunks[0].chapter == "第一章 一般规定"
    # 续行（一）（二）应并入第二条
    assert "（一）" in chunks[1].text
    assert chunks[2].chapter == "第二章 合同的订立"
    assert all(c.law_name == "中华人民共和国某法·合同编" for c in chunks)


def test_parse_markdown_law_source_metadata():
    chunks = parse_markdown_law(MD, "X", "http://src")
    assert chunks[0].source_url == "http://src"
    assert chunks[0].source_id


def test_dedupe_removes_duplicates():
    chunks = parse_markdown_law(MD, "X")
    doubled = chunks + chunks
    deduped = dedupe(doubled)
    assert len(deduped) == len(chunks)
    ids = [c.source_id for c in deduped]
    assert len(ids) == len(set(ids))