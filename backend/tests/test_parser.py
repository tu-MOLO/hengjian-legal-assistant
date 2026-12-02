"""合同解析与条款切分测试。"""
from __future__ import annotations

import pytest

from app.services.parser import (
    ContractParseError,
    _reflow_ocr_lines,
    _strip_repeated_furniture,
    parse_text,
    read_file,
    split_clauses,
)


def test_split_clauses_by_article_heads():
    text = "第一条 合同标的\n本合同标的为设备。\n第二条 价款\n价款为十万元。\n第三条 交付\n三十日内交付。"
    clauses = split_clauses(text)
    assert len(clauses) == 3
    assert clauses[0].index == 1
    assert "合同标的" in clauses[0].text
    assert clauses[2].index == 3


def test_split_clauses_without_heads_uses_paragraphs():
    text = "第一段内容。\n\n第二段内容。\n\n第三段内容。"
    clauses = split_clauses(text)
    assert len(clauses) == 3


def test_parse_text_empty_raises():
    with pytest.raises(ContractParseError):
        parse_text("   ", 1000)


def test_parse_text_too_long_raises():
    with pytest.raises(ContractParseError):
        parse_text("第一条 " + "x" * 100, max_length=50)


def test_parse_text_ok():
    result = parse_text("第一条 标题\n正文内容。", 1000)
    assert result.char_count > 0
    assert len(result.clauses) == 1


def test_read_file_txt():
    text = read_file("合同.txt", "第一条 内容".encode("utf-8"), max_bytes=1000)
    assert "第一条" in text


def test_read_file_empty_raises():
    with pytest.raises(ContractParseError):
        read_file("a.txt", b"", max_bytes=1000)


def test_read_file_unsupported_ext():
    with pytest.raises(ContractParseError):
        read_file("a.exe", b"abc", max_bytes=1000)


def test_read_file_too_large():
    with pytest.raises(ContractParseError):
        read_file("a.txt", b"x" * 100, max_bytes=10)


def test_read_file_image_uses_ocr(monkeypatch):
    from app.services import parser as parser_mod

    monkeypatch.setattr(parser_mod, "_ocr_image", lambda data: "第一条 图片合同\n正文内容。")
    text = read_file("scan.png", b"fake-image", max_bytes=1000)
    assert "图片合同" in text


def test_read_file_image_ocr_empty_raises(monkeypatch):
    from app.services import parser as parser_mod

    monkeypatch.setattr(parser_mod, "_ocr_image", lambda data: "")
    with pytest.raises(ContractParseError):
        read_file("scan.jpg", b"fake-image", max_bytes=1000)


def test_reflow_merges_wrapped_lines():
    lines = [
        "甲方：星辰网络科技有限公司，住所",
        "杭州市余杭区文一西路500号",
        "第一条 合同期限",
    ]
    rows = _reflow_ocr_lines(lines).splitlines()
    assert len(rows) == 2
    assert rows[0] == "甲方：星辰网络科技有限公司，住所杭州市余杭区文一西路500号"
    assert rows[1] == "第一条 合同期限"


def test_strip_repeated_furniture():
    pages = [
        ["星辰公司劳动合同 第1页", "第一条 内容甲"],
        ["星辰公司劳动合同 第2页", "第二条 内容乙"],
        ["星辰公司劳动合同 第3页", "第三条 内容丙"],
    ]
    cleaned = _strip_repeated_furniture(pages)
    assert cleaned[0] == ["第一条 内容甲"]
    assert all("第1页" not in line for page in cleaned for line in page)


def _render_text_png(text: str = "Payment Terms 12345") -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=24)
    png = page.get_pixmap(dpi=200).tobytes("png")
    doc.close()
    return png


def test_ocr_real_image():
    png = _render_text_png()
    text = read_file("scan.png", png, max_bytes=5 * 1024 * 1024)
    assert "Payment" in text or "Terms" in text


def test_ocr_scanned_pdf():
    import pymupdf

    png = _render_text_png()
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=png)
    pdf = doc.tobytes()
    doc.close()
    text = read_file("scan.pdf", pdf, max_bytes=50 * 1024 * 1024)
    assert "Payment" in text or "Terms" in text