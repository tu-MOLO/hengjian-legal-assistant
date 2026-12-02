"""RAG 索引与检索测试（使用明确标记的测试法律文本，不代表正式法律库）。"""
from __future__ import annotations

from app.config import get_settings
from app.services.rag import indexer
from app.services.rag.processing import parse_markdown_law
from app.services.rag.retriever import retrieve

TEST_MD = """## 第一章 总则

第一条 为了保护民事主体的合法权益，维护社会和经济秩序，制定本法。

第二条 民事主体从事民事活动，应当遵循自愿原则，按照自己的意思设立、变更、终止民事法律关系。
"""


def test_build_and_retrieve(isolated_env):
    settings = get_settings()
    chunks = parse_markdown_law(TEST_MD, "测试法律（测试数据）", "test://x")
    assert len(chunks) == 2

    indexer.save_chunks(chunks, settings)
    manifest = indexer.build_index(settings)
    assert manifest["article_count"] == len(chunks)
    assert manifest["law_count"] == 1

    results = retrieve("民事主体的合法权益", top_k=3, score_threshold=0.0, settings=settings)
    assert results, "应检索到条文"
    assert results[0].law_name == "测试法律（测试数据）"


def test_status_empty_when_no_data(isolated_env):
    settings = get_settings()
    status = indexer.get_status(settings)
    assert status.available is True
    assert status.article_count == 0
    assert status.status == "empty"


def test_clause_number_does_not_shortcut_retrieval(isolated_env):
    """合同条款序号不应触发法条精确匹配，否则向量与关键词召回被短路。"""
    settings = get_settings()
    chunks = parse_markdown_law(TEST_MD, "测试法律（测试数据）", "test://x")
    indexer.save_chunks(chunks, settings)
    indexer.build_index(settings)

    results = retrieve("第一条 民事主体的合法权益", top_k=3, score_threshold=0.0, settings=settings)
    assert results
    assert all(r.match_type != "article_no" for r in results), results


def test_explicit_law_article_still_matches(isolated_env):
    """《某法》第X条 的明确引用仍应精确命中。"""
    settings = get_settings()
    chunks = parse_markdown_law(TEST_MD, "测试法律（测试数据）", "test://x")
    indexer.save_chunks(chunks, settings)
    indexer.build_index(settings)

    results = retrieve("《测试法律》第二条", top_k=3, score_threshold=0.0, settings=settings)
    assert results
    assert results[0].article_no == "第二条"
    assert results[0].match_type == "article_no"


def test_threshold_filters_low_score(isolated_env):
    settings = get_settings()
    chunks = parse_markdown_law(TEST_MD, "测试法律（测试数据）", "test://x")
    indexer.save_chunks(chunks, settings)
    indexer.build_index(settings)
    results = retrieve("毫不相关的随机词汇", top_k=3, score_threshold=0.95, settings=settings)
    assert results == []