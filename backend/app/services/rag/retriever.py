"""检索服务：向量召回 + 关键词召回 + 条文号精确匹配。

- 条文号精确匹配：问题中出现“《某法》第X条”时直接定位，不依赖语义相似度。
- 关键词召回：BM25 覆盖法律术语的精确字面命中，弥补离线 hash 嵌入的语义短板。
- 元数据过滤：按法律、效力层级、地区、现行有效性限定检索范围。
- 父条回填：命中超长条文的款级子块时，返回完整条文供模型引用。
"""
from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from ...config import Settings, get_settings
from ...schemas import LawChunk, RetrievedArticle
from . import chroma_store, indexer
from .embeddings import create_embedder
from .processing import _CN_NUM, cn_to_int

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+")
_ARTICLE_Q_RE = re.compile(rf"第([{_CN_NUM}]+)条(?:之[{_CN_NUM}]+)?")
_LAW_Q_RE = re.compile(r"《([^》]{2,60})》")

_VECTOR_WEIGHT = 0.7
_KEYWORD_WEIGHT = 0.3
_K1 = 1.5
_B = 0.75


class RetrievalError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _terms(text: str) -> list[str]:
    out: list[str] = []
    for match in _TOKEN_RE.finditer(text or ""):
        token = match.group()
        if all("\u4e00" <= ch <= "\u9fff" for ch in token):
            if len(token) == 1:
                out.append(token)
            else:
                out.extend(token[i : i + 2] for i in range(len(token) - 1))
        else:
            out.append(token.lower())
    return out


@lru_cache(maxsize=6)
def _load_index(path_str: str, mtime: float):
    del mtime
    path = Path(path_str)
    if not path.exists():
        return {}, Counter(), [], 0.0
    chunks: list[LawChunk] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        chunks.append(LawChunk(**json.loads(line)))
    parents = {c.source_id: c for c in chunks if c.chunk_type == "article"}
    indexed = indexer.indexable_chunks(chunks)
    docs: list[tuple[LawChunk, Counter, int]] = []
    df: Counter = Counter()
    for chunk in indexed:
        tf = Counter(_terms(chunk.text))
        docs.append((chunk, tf, sum(tf.values())))
        for term in tf:
            df[term] += 1
    avgdl = sum(d[2] for d in docs) / len(docs) if docs else 0.0
    return parents, df, docs, avgdl


def _index(settings: Settings):
    path = indexer.chunks_path(settings)
    mtime = path.stat().st_mtime if path.exists() else 0.0
    parents, df, docs, avgdl = _load_index(str(path), mtime)
    return parents, df, docs, avgdl


def _bm25(terms: list[str], docs, df: Counter, avgdl: float) -> list[tuple[LawChunk, float]]:
    total = len(docs)
    if total == 0 or avgdl <= 0:
        return []
    scores: list[tuple[LawChunk, float]] = []
    for chunk, tf, dl in docs:
        score = 0.0
        for term in terms:
            freq = tf.get(term, 0)
            if not freq:
                continue
            idf = math.log(1 + (total - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * (freq * (_K1 + 1)) / (
                freq + _K1 * (1 - _B + _B * dl / avgdl)
            )
        if score > 0:
            scores.append((chunk, score))
    scores.sort(key=lambda x: x[1], reverse=True)
    return scores


def _name_score(target: str, chunk: LawChunk) -> int:
    """3=全名/ID 精确，2=去掉国名后精确，1=包含，0=不匹配。"""
    if not target:
        return 0
    if chunk.law_name == target or chunk.law_id == target:
        return 3
    short = chunk.law_name.replace("中华人民共和国", "")
    if short == target:
        return 2
    if target in chunk.law_name:
        return 1
    return 0


def _match_law_ids(target: str, parents: dict[str, LawChunk]) -> list[str]:
    best = 0
    ids: set[str] = set()
    for chunk in parents.values():
        if not chunk.law_id:
            continue
        score = _name_score(target, chunk)
        if score > best:
            best = score
            ids = {chunk.law_id}
        elif score == best and score > 0:
            ids.add(chunk.law_id)
    return sorted(ids) if best > 0 else []


def _resolve_law_ids(query: str, parents: dict[str, LawChunk]) -> list[str]:
    quoted = _LAW_Q_RE.findall(query)
    best = 0
    ids: set[str] = set()
    for chunk in parents.values():
        if not chunk.law_id:
            continue
        score = 0
        if quoted:
            for value in quoted:
                score = max(score, _name_score(value, chunk))
        elif chunk.law_name in query:
            score = 3
        else:
            short = chunk.law_name.replace("中华人民共和国", "")
            if len(short) >= 3 and short in query:
                score = 2
        if score > best:
            best = score
            ids = {chunk.law_id}
        elif score == best and score > 0:
            ids.add(chunk.law_id)
    return sorted(ids) if best > 0 else []


def _explicit_articles(
    query: str,
    parents: dict[str, LawChunk],
    top_k: int,
    in_force_only: bool,
    law_name: str | None = None,
    level: str | None = None,
    region: str | None = None,
    law_ids: list[str] | None = None,
) -> list[RetrievedArticle]:
    match = _ARTICLE_Q_RE.search(query)
    if not match:
        return []
    number = cn_to_int(match.group(1))
    if number <= 0:
        return []

    # 精确条文号必须是「《某法》第X条」这类明确引用。
    # 合同条款本身以「第一条/第3条」开头，若同样触发精确匹配，
    # 会把各法律的同号总则条文全部召回并提前返回，向量与 BM25 两路被短路。
    resolved = set(_resolve_law_ids(query, parents))
    if not resolved and not law_name:
        return []
    if law_name:
        wanted = set(_match_law_ids(law_name, parents))
        if not wanted:
            return []
        resolved = resolved & wanted if resolved else wanted
    if law_ids:
        resolved = resolved & set(law_ids) if resolved else set(law_ids)
    if not resolved:
        return []
    candidates = [
        c
        for c in parents.values()
        if c.article_num == number
        and (not in_force_only or c.in_force)
        and (not level or c.level == level)
        and (not region or c.region == region)
        and (not resolved or c.law_id in resolved)
    ]
    if not candidates:
        return []

    def rank(c: LawChunk) -> tuple[int, int, int]:
        by_name = 0 if (resolved and c.law_id in resolved) else 1
        by_level = 0 if c.level == "法律" else 1
        return by_name, by_level, len(c.law_name)

    candidates.sort(key=rank)
    return [_to_article(c, 1.0, "article_no") for c in candidates[:top_k]]


def _to_article(chunk: LawChunk, score: float, match_type: str) -> RetrievedArticle:
    return RetrievedArticle(
        law_id=chunk.law_id,
        law_name=chunk.law_name,
        division=chunk.division,
        level=chunk.level,
        category=chunk.category,
        version=chunk.version,
        publish=chunk.publish,
        valid_from=chunk.valid_from,
        valid_to=chunk.valid_to,
        in_force=chunk.in_force,
        region=chunk.region,
        chapter=chunk.chapter,
        article_no=chunk.article_no,
        article_num=chunk.article_num,
        text=chunk.text,
        source_url=chunk.source_url,
        score=round(float(score), 4),
        match_type=match_type,
        parent_id=chunk.parent_id,
    )


def _build_where(
    parents: dict[str, LawChunk],
    law_name: str | None,
    level: str | None,
    region: str | None,
    in_force_only: bool,
    law_ids: list[str] | None = None,
) -> dict | None:
    conditions: list[dict] = []
    if in_force_only:
        conditions.append({"in_force": True})
    if level:
        conditions.append({"level": level})
    if region:
        conditions.append({"region": region})
    if law_ids:
        conditions.append({"law_id": {"$in": sorted(set(law_ids))}})
    if law_name:
        target = law_name.strip()
        law_ids = _match_law_ids(target, parents)
        if law_ids:
            conditions.append({"law_id": {"$in": law_ids}})
        else:
            conditions.append({"law_name": {"$eq": target}})
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


def _search(
    query: str,
    *,
    top_k: int,
    threshold: float,
    settings: Settings,
    law_name: str | None = None,
    level: str | None = None,
    region: str | None = None,
    in_force_only: bool = True,
    law_ids: list[str] | None = None,
) -> list[RetrievedArticle]:
    parents, df, docs, avgdl = _index(settings)
    available = {c.law_id for c in parents.values() if c.law_id}
    effective_ids = [x for x in law_ids if x in available] if law_ids else None
    if law_ids and not effective_ids:
        effective_ids = None

    exact = _explicit_articles(
        query,
        parents,
        top_k,
        in_force_only,
        law_name=law_name,
        level=level,
        region=region,
        law_ids=effective_ids,
    )
    if exact:
        return exact

    embedder, embed_msg = create_embedder(settings)
    if embed_msg:
        # 降级提示此前被丢弃，用户在使用检索时完全看不到。
        logging.getLogger(__name__).warning(embed_msg)
    try:
        q_emb = embedder.embed(query)
    except Exception as exc:
        raise RetrievalError(f"嵌入计算失败：{type(exc).__name__}") from exc

    where = _build_where(
        parents, law_name, level, region, in_force_only, law_ids=effective_ids
    )
    name_ids = set(_match_law_ids(law_name, parents)) if law_name else set()
    scope = set(effective_ids) if effective_ids else set()

    def allowed(chunk: LawChunk) -> bool:
        if scope and chunk.law_id not in scope:
            return False
        if in_force_only and not chunk.in_force:
            return False
        if level and chunk.level != level:
            return False
        if region and chunk.region != region:
            return False
        if law_name:
            if name_ids and chunk.law_id not in name_ids:
                return False
            if not name_ids and chunk.law_name != law_name:
                return False
        return True

    try:
        raw = chroma_store.query(
            q_emb,
            n_results=max(top_k * 4, top_k),
            settings=settings,
            where=where,
        )
    except Exception:
        # 向量索引缺失、损坏或加载失败时降级为纯关键词检索。
        # 条文号精确匹配与 BM25 均从本地 chunks 文件计算，不依赖 chroma。
        raw = []

    vector: dict[str, tuple[dict, float]] = {}
    for row in raw:
        vector[row["id"]] = (row, max(0.0, 1.0 - float(row.get("distance", 1.0))))

    query_terms = sorted(set(_terms(query)))
    kw_scores = _bm25(query_terms, docs, df, avgdl) if query_terms else []
    kw_scores = [(chunk, score) for chunk, score in kw_scores if allowed(chunk)]
    max_kw = kw_scores[0][1] if kw_scores else 0.0
    keyword = {
        chunk.source_id: score / max_kw
        for chunk, score in kw_scores[: max(top_k * 4, top_k)]
    }
    chunk_by_id = {c.source_id: c for c, _tf, _dl in docs}

    merged: dict[str, tuple[LawChunk, float, str]] = {}
    for sid in set(vector) | set(keyword):
        row, vec_score = vector.get(sid, ({}, 0.0))
        kw_score = keyword.get(sid, 0.0)
        chunk = chunk_by_id.get(sid)
        if chunk is None and row:
            chunk = _chunk_from_row(row)
        if chunk is None:
            continue
        fused = _VECTOR_WEIGHT * vec_score + _KEYWORD_WEIGHT * kw_score
        keep = vec_score >= threshold or (kw_score > 0 and fused >= min(threshold, 0.1))
        if not keep:
            continue
        match_type = "keyword" if (kw_score > 0 and vec_score < threshold) else "vector"
        merged[sid] = (chunk, max(vec_score, fused), match_type)

    results: list[RetrievedArticle] = list(exact)
    seen: set[str] = {a.law_id + "|" + a.article_no for a in exact}
    ordered = sorted(merged.values(), key=lambda x: x[1], reverse=True)
    for chunk, score, match_type in ordered:
        parent = parents.get(chunk.parent_id) if chunk.parent_id else None
        target = parent or chunk
        key = f"{target.law_id}|{target.article_no}"
        if key in seen:
            continue
        seen.add(key)
        results.append(_to_article(target, score, match_type))
        if len(results) >= top_k:
            break

    results.sort(key=lambda r: (r.match_type != "article_no", -r.score))
    return results[:top_k]


def _chunk_from_row(row: dict) -> LawChunk | None:
    meta = row.get("metadata") or {}
    if not meta:
        return None
    return LawChunk(
        law_id=str(meta.get("law_id", "")),
        law_name=str(meta.get("law_name", "")),
        division=str(meta.get("division", "")),
        level=str(meta.get("level", "")),
        category=str(meta.get("category", "")),
        version=str(meta.get("version", "")),
        publish=str(meta.get("publish", "")),
        valid_from=str(meta.get("valid_from", "")),
        valid_to=str(meta.get("valid_to", "2099-12-31")),
        in_force=bool(meta.get("in_force", True)),
        region=str(meta.get("region", "")),
        chapter=str(meta.get("chapter", "")),
        article_no=str(meta.get("article_no", "")),
        article_num=int(meta.get("article_num", 0)),
        text=row.get("document", ""),
        source_url=str(meta.get("source_url", "")),
        source_id=str(meta.get("source_id", row.get("id", ""))),
        parent_id=str(meta.get("parent_id", "")),
        chunk_type=str(meta.get("chunk_type", "article")),
    )


def retrieve(
    query: str,
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
    law_name: str | None = None,
    level: str | None = None,
    region: str | None = None,
    in_force_only: bool = True,
    law_ids: list[str] | None = None,
    settings: Settings | None = None,
) -> list[RetrievedArticle]:
    """检索相关条文。"""
    settings = settings or get_settings()
    top_k = top_k or settings.retrieval_top_k
    threshold = settings.retrieval_score_threshold if score_threshold is None else score_threshold
    return _search(
        query,
        top_k=top_k,
        threshold=threshold,
        settings=settings,
        law_name=law_name,
        level=level,
        region=region,
        in_force_only=in_force_only,
        law_ids=law_ids,
    )


def retrieve_many(
    queries: list[str],
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
    max_total: int = 12,
    law_name: str | None = None,
    level: str | None = None,
    region: str | None = None,
    in_force_only: bool = True,
    law_ids: list[str] | None = None,
    settings: Settings | None = None,
) -> list[RetrievedArticle]:
    """对多个查询（如多个合同条款）批量检索并合并去重。"""
    settings = settings or get_settings()
    top_k = top_k or settings.retrieval_top_k
    threshold = settings.retrieval_score_threshold if score_threshold is None else score_threshold

    seen: set[str] = set()
    merged: list[RetrievedArticle] = []
    for query in queries:
        query = (query or "").strip()
        if not query:
            continue
        items = _search(
            query,
            top_k=top_k,
            threshold=threshold,
            settings=settings,
            law_name=law_name,
            level=level,
            region=region,
            in_force_only=in_force_only,
            law_ids=law_ids,
        )
        for item in items:
            key = f"{item.law_id}|{item.article_no}"
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
    merged.sort(key=lambda r: r.score, reverse=True)
    return merged[:max_total]