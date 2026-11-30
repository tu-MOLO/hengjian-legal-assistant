"""ChromaDB 持久化向量库封装。

统一封装集合创建、写入、查询与计数，屏蔽不同 chromadb 版本 API 差异。
当 ChromaDB 不可用时抛出 :class:`ChromaUnavailable`，由上层转化为明确的用户提示。
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from ...config import Settings, get_settings
from ...schemas import LawChunk

COLLECTION_NAME = "law_articles"


class ChromaUnavailable(Exception):
    """ChromaDB 不可用（未安装或初始化失败）。"""


def _import_chromadb():
    try:
        import chromadb  # noqa: F401
    except Exception as exc:  # pragma: no cover - 环境相关
        raise ChromaUnavailable(
            "向量索引组件不可用，已自动切换为关键词检索；重新安装应用可恢复完整语义检索。"
        ) from exc
    return chromadb


def _resolve_chroma_dir(settings: Settings) -> Path:
    """返回 ChromaDB 可用的索引目录。

    ChromaDB 的 HNSW 索引读取不支持含非 ASCII 字符的路径，
    安装目录为中文时（例如 D:\\Software\\衡鉴）会把索引迁到用户目录下。
    """
    configured = Path(settings.chroma_dir)
    try:
        str(configured).encode("ascii")
        return configured
    except UnicodeEncodeError:
        pass

    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    target = Path(local) / "Hengjian" / "chroma"
    if not (target / "chroma.sqlite3").exists() and (configured / "chroma.sqlite3").exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(configured, target, dirs_exist_ok=True)
    return target


def get_client(settings: Settings | None = None):
    settings = settings or get_settings()
    chromadb = _import_chromadb()
    path = _resolve_chroma_dir(settings)
    path.mkdir(parents=True, exist_ok=True)
    try:
        return chromadb.PersistentClient(path=str(path))
    except Exception as exc:  # pragma: no cover
        raise ChromaUnavailable(f"ChromaDB 初始化失败：{type(exc).__name__}") from exc


def get_or_create_collection(client):
    """获取或创建使用余弦距离的集合，兼容新旧版本 API。"""
    attempts = [
        lambda: client.get_or_create_collection(
            name=COLLECTION_NAME,
            configuration={"hnsw": {"space": "cosine"}},
        ),
        lambda: client.get_or_create_collection(
            name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
        ),
        lambda: client.get_or_create_collection(name=COLLECTION_NAME),
    ]
    last_exc: Exception | None = None
    for attempt in attempts:
        try:
            return attempt()
        except Exception as exc:  # noqa: PERF203
            last_exc = exc
            continue
    raise ChromaUnavailable(f"无法创建向量集合：{last_exc}")


def metadata_of(c: LawChunk) -> dict[str, Any]:
    return {
        "law_id": c.law_id,
        "law_name": c.law_name,
        "division": c.division,
        "level": c.level,
        "category": c.category,
        "version": c.version,
        "publish": c.publish,
        "valid_from": c.valid_from,
        "valid_to": c.valid_to,
        "in_force": bool(c.in_force),
        "region": c.region,
        "chapter": c.chapter,
        "article_no": c.article_no,
        "article_num": int(c.article_num),
        "source_url": c.source_url,
        "source_id": c.source_id,
        "parent_id": c.parent_id,
        "chunk_type": c.chunk_type,
    }


def add_chunks(
    chunks: list[LawChunk],
    embeddings: list[list[float]],
    settings: Settings | None = None,
    batch_size: int = 256,
) -> int:
    """批量写入条文分块与向量，返回写入条数。"""
    client = get_client(settings)
    collection = get_or_create_collection(client)
    total = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        emb = embeddings[start : start + batch_size]
        collection.add(
            ids=[c.source_id for c in batch],
            documents=[c.text for c in batch],
            metadatas=[metadata_of(c) for c in batch],
            embeddings=emb,
        )
        total += len(batch)
    return total


def reset_collection(settings: Settings | None = None) -> None:
    """删除并重建集合。"""
    client = get_client(settings)
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    get_or_create_collection(client)


def count(settings: Settings | None = None) -> int:
    client = get_client(settings)
    collection = get_or_create_collection(client)
    return int(collection.count())


def _normalize_rows(res: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ids = (res.get("ids") or [[]])[0] if res.get("ids") and isinstance(res["ids"][0], list) else res.get("ids") or []
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    for i, _id in enumerate(ids):
        out.append(
            {
                "id": _id,
                "document": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) and metas[i] else {},
                "distance": float(dists[i]) if i < len(dists) else 1.0,
            }
        )
    return out


def query(
    query_embedding: list[float],
    n_results: int,
    settings: Settings | None = None,
    where: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """向量检索，返回 [{id, document, metadata, distance}]。"""
    client = get_client(settings)
    collection = get_or_create_collection(client)
    total = collection.count()
    if total == 0:
        return []
    n = max(1, min(n_results, total))
    kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": n,
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where
    res = collection.query(**kwargs)
    return _normalize_rows(res)


def get_where(
    where: dict[str, Any],
    settings: Settings | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """按元数据条件精确查询条文。"""
    client = get_client(settings)
    collection = get_or_create_collection(client)
    res = collection.get(
        where=where,
        limit=limit,
        include=["documents", "metadatas"],
    )
    rows: list[dict[str, Any]] = []
    ids = res.get("ids") or []
    docs = res.get("documents") or []
    metas = res.get("metadatas") or []
    for i, _id in enumerate(ids):
        rows.append(
            {
                "id": _id,
                "document": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) and metas[i] else {},
                "distance": 0.0,
            }
        )
    return rows