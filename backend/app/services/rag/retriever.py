"""检索服务：把问题/风险点转为向量，检索最相关法律条文并按阈值过滤噪声。"""
from __future__ import annotations

from ...config import Settings, get_settings
from ...schemas import RetrievedArticle
from . import chroma_store
from .embeddings import create_embedder


class RetrievalError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def retrieve(
    query: str,
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
    settings: Settings | None = None,
) -> list[RetrievedArticle]:
    """检索相关条文。

    相似度阈值过滤：低于阈值的明显无关结果被丢弃，避免为凑数量而引入噪声。
    索引未建立、ChromaDB 不可用或嵌入失败时抛出 :class:`RetrievalError`，
    由调用方明确提示“当前回答未获得知识库支持”。
    """
    settings = settings or get_settings()
    top_k = top_k or settings.retrieval_top_k
    threshold = settings.retrieval_score_threshold if score_threshold is None else score_threshold

    embedder, _msg = create_embedder(settings)
    try:
        q_emb = embedder.embed(query)
    except Exception as exc:
        raise RetrievalError(f"嵌入计算失败：{type(exc).__name__}") from exc

    try:
        raw = chroma_store.query(q_emb, n_results=max(top_k * 3, top_k), settings=settings)
    except chroma_store.ChromaUnavailable as exc:
        raise RetrievalError(str(exc)) from exc

    results: list[RetrievedArticle] = []
    for item in raw:
        distance = item.get("distance", 1.0)
        score = 1.0 - distance  # cosine distance -> similarity
        if score < threshold:
            continue
        meta = item.get("metadata") or {}
        results.append(
            RetrievedArticle(
                law_name=str(meta.get("law_name", "")),
                chapter=str(meta.get("chapter", "")),
                article_no=str(meta.get("article_no", "")),
                text=item.get("document", ""),
                source_url=str(meta.get("source_url", "")),
                score=round(float(score), 4),
            )
        )

    results.sort(key=lambda r: r.score, reverse=True)
    return results[:top_k]

def retrieve_many(
    queries: list[str],
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
    max_total: int = 12,
    settings: Settings | None = None,
) -> list[RetrievedArticle]:
    """对多个查询（如多个合同条款）批量检索并合并去重。

    复用同一个嵌入器，避免重复加载模型；结果按得分排序并限制总量，控制上下文长度。
    """
    settings = settings or get_settings()
    top_k = top_k or settings.retrieval_top_k
    threshold = settings.retrieval_score_threshold if score_threshold is None else score_threshold

    embedder, _msg = create_embedder(settings)
    seen: set[str] = set()
    merged: list[RetrievedArticle] = []
    for q in queries:
        q = (q or "").strip()
        if not q:
            continue
        try:
            q_emb = embedder.embed(q)
            raw = chroma_store.query(q_emb, n_results=top_k, settings=settings)
        except chroma_store.ChromaUnavailable as exc:
            raise RetrievalError(str(exc)) from exc
        except Exception as exc:  # 嵌入失败
            raise RetrievalError(f"嵌入计算失败：{type(exc).__name__}") from exc
        for item in raw:
            score = 1.0 - item.get("distance", 1.0)
            if score < threshold:
                continue
            meta = item.get("metadata") or {}
            key = f"{meta.get('law_name','')}|{meta.get('article_no','')}"
            if key in seen:
                continue
            seen.add(key)
            merged.append(
                RetrievedArticle(
                    law_name=str(meta.get("law_name", "")),
                    chapter=str(meta.get("chapter", "")),
                    article_no=str(meta.get("article_no", "")),
                    text=item.get("document", ""),
                    source_url=str(meta.get("source_url", "")),
                    score=round(float(score), 4),
                )
            )
    merged.sort(key=lambda r: r.score, reverse=True)
    return merged[:max_total]