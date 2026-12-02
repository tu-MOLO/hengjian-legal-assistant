"""鲁棒性样本真实 OCR 回归测试。

样本位于仓库外的工作区目录，通过环境变量 ``LEGAL_OCR_ROBUST_SAMPLES`` 指定；
目录不存在时整组跳过。断言基于真实 OCR 输出，不 monkeypatch 引擎。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from app.services.parser import parse_text, read_file

SAMPLE_DIR = Path(
    os.environ.get(
        "LEGAL_OCR_ROBUST_SAMPLES",
        r"C:\Users\molo\WorkBuddy\2026-12-02-15-12-44\ocr_test\robustness_samples",
    )
)
pytestmark = pytest.mark.skipif(not SAMPLE_DIR.is_dir(), reason="未找到鲁棒性样本目录")

MAX_BYTES = 50 * 1024 * 1024
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _parse(name: str):
    data = (SAMPLE_DIR / name).read_bytes()
    warnings: list[str] = []
    text = read_file(name, data, MAX_BYTES, 50, warnings)
    return parse_text(text, 200_000, extra_warnings=warnings), warnings


@pytest.fixture(scope="module")
def parsed():
    cache: dict[str, tuple] = {}

    def get(name: str):
        if name not in cache:
            cache[name] = _parse(name)
        return cache[name]

    return get


def _clause_order(result) -> list[int]:
    order = []
    for clause in result.clauses:
        match = re.match(r"^\s*第\s*([一二三四五六七八九十0-9]+)\s*条", clause.heading)
        if match:
            token = match.group(1)
            order.append(int(token) if token.isdigit() else CN_NUM.get(token, 99))
    return order


def test_rotated_page_reading_order(parsed):
    """整页旋转 90° 时条款顺序仍应为第一、第二、第三条。"""
    result, _ = parsed("R10_rot90.png")
    assert _clause_order(result) == [1, 2, 3]
    assert "设备采购合同" in result.raw_text


def test_two_column_reading_order(parsed):
    """双栏排版不应按 y 交错左右栏，条款顺序仍应递增。"""
    result, _ = parsed("R12_twocolumn.png")
    assert _clause_order(result) == [1, 2, 3]
    assert "设备采购合同" in result.raw_text


def test_multipage_tiff_all_frames(parsed):
    """多页 TIFF 应逐帧识别，第二页内容不得整页丢失。"""
    result, _ = parsed("R18_multipage.tiff")
    assert result.raw_text.count("广州星海科技有限公司") >= 3
    assert "第一条" in result.raw_text
    assert "第三条" in result.raw_text


def test_english_page_number_removed(parsed):
    """Page N of M 形式的页码不应残留在正文。"""
    result, _ = parsed("R23_pageformats.pdf")
    assert "Page 2 of3" not in result.raw_text
    assert "Page 2 of 3" not in result.raw_text


def test_fullwidth_punctuation_normalized(parsed):
    """OCR 产生的全角逗号不应破坏金额锚点。"""
    result, _ = parsed("R15_smallfont.png")
    assert "¥128,000.00" in result.raw_text
    assert "¥128，000.00" not in result.raw_text


def test_degraded_images_keep_fragments(parsed):
    """图像退化不应造成关键锚点丢失。"""
    manifest = json.loads(
        (SAMPLE_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    for item in manifest:
        if item["category"] != "图像退化" or item["case"] == "R01":
            continue
        result, _ = parsed(item["file"])
        for fragment in item["keys"]:
            assert fragment in result.raw_text, (item["case"], fragment)
