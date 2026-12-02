"""审查输入构造的纯函数测试，不依赖真实模型。"""
from __future__ import annotations

from types import SimpleNamespace

from app.config import get_settings
from app.enums import ContractType, Stance
from app.services.contract_review import _build_user_prompt
from app.services.review_context import (
    CLAUSE_KEYWORDS,
    OMISSION_MARK,
    build_rag_queries,
    compress_text,
    effective_clause_limit,
    sanitize_warnings,
)


def _clause(index: int, text: str, heading: str = "") -> SimpleNamespace:
    return SimpleNamespace(index=index, text=text, heading=heading)


def test_compress_short_returns_original():
    text = "第一条 付款。甲方应当支付价款。"
    assert compress_text(text, limit=3000, head_chars=1200, tail_chars=400) == text


def test_compress_long_keeps_head_keywords_and_tail():
    # 文本需明显长于 limit，才会走压缩分支。
    head = "第一条 合同标的。" + "甲方向乙方采购设备一批。" * 120
    middle = "甲方应当在收到发票后15个工作日内支付价款，逾期承担违约金。"
    filler = "双方确认上述事项属实。" * 120
    tail = "本合同自双方签字之日起生效。" + "未尽事宜另行协商。" * 60
    text = head + filler + middle + filler + tail
    assert len(text) > 3000

    out = compress_text(
        text,
        limit=3000,
        head_chars=1200,
        tail_chars=400,
        keywords=CLAUSE_KEYWORDS,
    )
    assert OMISSION_MARK in out
    assert out.startswith(head[:100])
    assert "15个工作日内支付价款" in out
    assert out.endswith("未尽事宜另行协商。")


def test_compress_all_kept_chunks_are_verbatim():
    text = (
        "开头说明句。" + "普通描述句。" * 100
        + "乙方应当赔偿甲方损失。" + "普通收尾句。" * 100
        + "结尾生效句。"
    )
    out = compress_text(text, limit=1200, head_chars=500, tail_chars=200)
    for piece in out.split(OMISSION_MARK):
        assert piece in text, "每个保留片段必须是原文的精确切片"
    assert len(out) <= len(text)


def test_compress_keyword_priority():
    text = (
        "开头。" + "这是一句没有任何关键信息的描述。" * 60
        + "乙方应当赔偿甲方损失。" + "又是一句无关描述。" * 60
        + "结尾。"
    )
    out = compress_text(text, limit=900, head_chars=400, tail_chars=200)
    assert "乙方应当赔偿甲方损失。" in out


def test_compress_no_keyword_fallback():
    text = "开头。" + "描述句。" * 400 + "结尾。"
    out = compress_text(text, limit=800, head_chars=300, tail_chars=200)
    assert OMISSION_MARK in out
    assert len(out) < len(text)


def test_effective_clause_limit_respects_total_budget():
    settings = get_settings()
    assert effective_clause_limit(1, settings) <= settings.review_clause_char_limit
    assert effective_clause_limit(200, settings) == 600


def test_build_user_prompt_contains_all_clauses_and_marker_note():
    settings = get_settings()
    clauses = [
        _clause(1, "第一条 标的。", "第一条 标的"),
        _clause(2, "第二条 价款。", "第二条 价款"),
        _clause(3, "第三条 违约。", "第三条 违约"),
    ]
    prompt = _build_user_prompt(
        ContractType.SALES, Stance.NEUTRAL, clauses, [], settings=settings
    )
    assert "共 3 个条款" in prompt
    assert "[条款1] 第一条 标的" in prompt
    assert "[条款3] 第三条 违约" in prompt
    assert OMISSION_MARK in prompt
    assert "禁止纳入 anchor.quote" in prompt
    assert "legal_basis_ids 必须为空数组" in prompt


def test_build_user_prompt_hard_cap_keeps_indices():
    settings = get_settings().model_copy(update={"review_prompt_hard_chars": 20})
    clauses = [_clause(i, f"第{i}条 内容。", f"第{i}条") for i in range(1, 6)]
    prompt = _build_user_prompt(
        ContractType.SALES, Stance.NEUTRAL, clauses, [], settings=settings
    )
    for i in range(1, 6):
        assert f"[条款{i}]" in prompt
    assert "未纳入正文，不得引用" in prompt


def test_build_rag_queries_small_document():
    clauses = [_clause(1, "付款条款"), _clause(2, "验收条款")]
    queries = build_rag_queries(clauses, max_queries=8)
    assert len(queries) == 2
    assert "付款条款" in queries[0]


def test_build_rag_queries_strips_clause_numbers():
    """合同条款的「第X条」不得进入检索查询，否则会触发法条号精确匹配短路。"""
    clauses = [
        _clause(1, "甲方应在收到发票后30日内付款。", "第一条 付款方式"),
        _clause(2, "违约金按日万分之五计算。", "第六条 违约责任"),
        _clause(3, "争议提交甲方所在地法院。", "第十二条 争议解决"),
    ]
    queries = build_rag_queries(clauses, max_queries=8)
    joined = " ".join(queries)
    for num in ("第一条", "第六条", "第十二条"):
        assert num not in joined
    assert "付款方式" in joined
    assert "违约责任" in joined
    assert "甲方应在收到发票后30日内付款" in joined


def test_build_rag_queries_covers_all_topics():
    topics = [
        "甲方应当付款", "乙方负责交付验收", "合同期限届满",
        "违约赔偿", "提供担保", "保密义务", "争议仲裁", "甲方主体资质",
    ]
    clauses = [
        _clause(i + 1, f"{topic}，第{i}条特别约定。", f"第{i + 1}条")
        for i in range(60)
        for topic in [topics[i % len(topics)]]
    ]
    queries = build_rag_queries(clauses, max_queries=8)
    assert 0 < len(queries) <= 8
    joined = " ".join(queries)
    for clause in clauses:
        assert (clause.heading or clause.text[:60]) in joined or clause.text[:60] in joined


def test_sanitize_warnings_limits_and_deduplicates():
    raw = ["  提示A  ", "提示A", "带有\n控制\u0001字符的提示", "X" * 300] + [f"提示{i}" for i in range(8)]
    cleaned = sanitize_warnings(raw)
    assert len(cleaned) <= 10
    assert "提示A" in cleaned
    assert cleaned.count("提示A") == 1
    assert "\u0001" not in " ".join(cleaned)
    assert all(len(item) <= 200 for item in cleaned)
