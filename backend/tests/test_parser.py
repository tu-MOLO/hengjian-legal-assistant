"""合同解析与条款切分测试。"""
from __future__ import annotations

import pytest

from app.services.parser import (
    ContractParseError,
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