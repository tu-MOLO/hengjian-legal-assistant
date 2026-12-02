"""扫描件 OCR 与文档识别真实回归测试。

样本位于仓库外的工作区目录，通过环境变量 ``LEGAL_OCR_SAMPLES`` 指定；
目录不存在时整组跳过，避免 CI 环境因缺少样本而失败。全部断言基于真实
OCR 输出，不 monkeypatch 引擎。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services.parser import _LEVEL1_RE, parse_text, read_file

SAMPLE_DIR = Path(
    os.environ.get(
        "LEGAL_OCR_SAMPLES",
        r"C:\Users\molo\WorkBuddy\2026-12-02-15-12-44\测试合同样本",
    )
)
pytestmark = pytest.mark.skipif(not SAMPLE_DIR.is_dir(), reason="未找到 OCR 样本目录")

MAX_BYTES = 50 * 1024 * 1024
SCAN_PDF = "03_技术服务合同_扫描PDF_有页眉.pdf"
PNG_P1 = "04_技术服务合同_图片版_无页眉_P1.png"
PNG_P2 = "04_技术服务合同_图片版_无页眉_P2.png"
JPG = "08_保密协议_图片版_有页眉.jpg"


def _parse(name: str):
    data = (SAMPLE_DIR / name).read_bytes()
    warnings: list[str] = []
    text = read_file(name, data, MAX_BYTES, 50, warnings)
    return parse_text(text, 200_000, extra_warnings=warnings), warnings


@pytest.fixture(scope="module")
def parsed():
    """每个样本只跑一次真实 OCR，供同组用例共享。"""
    cache: dict[str, tuple] = {}

    def get(name: str):
        if name not in cache:
            cache[name] = _parse(name)
        return cache[name]

    return get


def _level1(result) -> list:
    return [clause for clause in result.clauses if _LEVEL1_RE.match(clause.heading)]


def test_scan_furniture_removed(parsed):
    result, _ = parsed(SCAN_PDF)
    for fragment in (
        "广州星河科技有限公司",
        "合同编号：HX-2026-0315",
        "第 1 页",
        "第 3 页",
    ):
        assert fragment not in result.raw_text


def test_scan_level1_clause_count(parsed):
    result, _ = parsed(SCAN_PDF)
    assert len(_level1(result)) == 8
    assert not any(
        clause.heading.startswith(("1.1", "1.2", "2.1", "2.2"))
        for clause in result.clauses
    )


def test_scan_heading_not_truncated(parsed):
    result, _ = parsed(SCAN_PDF)
    for clause in result.clauses:
        if not clause.heading:
            continue
        assert len(clause.heading) <= 40
        assert not clause.heading.endswith("…")
        assert "三个模" not in clause.heading


def test_scan_warnings(parsed):
    _, warnings = parsed(SCAN_PDF)
    assert any("页码不连续" in warning for warning in warnings)
    assert any("页眉公司名" in warning for warning in warnings)


def test_jpg_title_not_glued(parsed):
    result, _ = parsed(JPG)
    assert any(clause.heading == "第一条 保密信息范围" for clause in result.clauses)
    assert not any(
        "保密信息范围保密信息" in clause.heading for clause in result.clauses
    )


def test_jpg_furniture_removed(parsed):
    result, _ = parsed(JPG)
    assert "No.BM-2026-08" not in result.raw_text
    assert "第 1 页" not in result.raw_text
    assert "以下无正文" in result.raw_text


def test_png_subclauses_not_separate(parsed):
    result, _ = parsed(PNG_P1)
    assert len(_level1(result)) == 4
    assert not any(
        clause.heading.startswith(("1.1", "1.4", "2.1"))
        for clause in result.clauses
    )


def test_png_page_no_removed(parsed):
    result, _ = parsed(PNG_P2)
    assert "第 1 页" not in result.raw_text
    assert any(clause.heading.startswith("第五条") for clause in result.clauses)
    assert any("违约责任" in clause.heading for clause in result.clauses)


@pytest.mark.parametrize(
    ("name", "fragments"),
    [
        (SCAN_PDF, ["¥130,000.00", "民典法", "2026年3月30日", "广州星海科技有限公司"]),
        (PNG_P1, ["¥12,0000.00", "广州星海科技有限公司"]),
        (JPG, ["3年内有效", "终止后5年"]),
    ],
)
def test_key_fragments_preserved(parsed, name, fragments):
    result, _ = parsed(name)
    for fragment in fragments:
        assert fragment in result.raw_text


@pytest.mark.parametrize("name", [SCAN_PDF, PNG_P1, PNG_P2, JPG])
def test_clause_text_starts_with_heading(parsed, name):
    result, _ = parsed(name)
    for clause in result.clauses:
        if clause.heading:
            assert clause.text.startswith(clause.heading)
