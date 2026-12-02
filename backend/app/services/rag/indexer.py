"""索引构建与知识库状态检查。

提供内容库初始化、重建索引与状态读取，供脚本和 API 复用。
manifest 记录真实导入来源与数量，绝不虚构文档数量。
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ...config import Settings, get_settings
from ...schemas import KnowledgeBaseStatus, LawChunk
from . import chroma_store
from .embeddings import create_embedder, describe_embedder, same_model_reference


def chunks_path(settings: Settings) -> Path:
    return Path(settings.laws_data_dir) / "chunks.jsonl"


def load_chunks(settings: Settings | None = None) -> list[LawChunk]:
    settings = settings or get_settings()
    path = chunks_path(settings)
    if not path.exists():
        return []
    out: list[LawChunk] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        out.append(LawChunk(**json.loads(line)))
    return out


def save_chunks(chunks: list[LawChunk], settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    path = chunks_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c.model_dump(), ensure_ascii=False) + "\n")
    return path


def indexable_chunks(chunks: list[LawChunk]) -> list[LawChunk]:
    """父条如已拆出款级子块，则父条只用于回填，不进入向量索引。"""
    has_children = {c.parent_id for c in chunks if c.parent_id}
    return [
        c for c in chunks
        if c.chunk_type != "article" or c.source_id not in has_children
    ]


def read_manifest(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    path = Path(settings.law_index_manifest)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def source_file(settings: Settings) -> Path:
    return Path(settings.laws_data_dir) / "source.json"


def read_source(settings: Settings | None = None) -> dict:
    """读取数据来源说明（由数据获取脚本写入）。"""
    settings = settings or get_settings()
    path = source_file(settings)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _write_manifest(manifest: dict, settings: Settings) -> None:
    path = Path(settings.law_index_manifest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def build_index(
    settings: Settings | None = None, progress_cb=None
) -> dict:
    """读取 chunks.jsonl 并重建 ChromaDB 索引，返回 manifest。

    ``progress_cb(done, total)`` 可选，用于分批嵌入时上报进度；
    不传时行为与以往一致。
    """
    settings = settings or get_settings()
    chunks = load_chunks(settings)
    if not chunks:
        raise ValueError("未找到可索引的条文数据，请先运行数据获取脚本生成 chunks.jsonl。")

    to_index = indexable_chunks(chunks)
    embedder, warning = create_embedder(settings)

    texts = [c.text for c in to_index]
    batch_size = 128
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        embeddings.extend(embedder.embed_many(texts[start : start + batch_size]))
        if progress_cb is not None:
            progress_cb(min(start + batch_size, len(texts)), len(texts))

    chroma_store.reset_collection(settings)
    total = chroma_store.add_chunks(to_index, embeddings, settings=settings)

    articles = [c for c in chunks if c.chunk_type == "article"]
    law_ids = sorted({c.law_id or c.law_name for c in articles})
    laws = sorted({c.law_name for c in articles})
    law_titles = sorted(
        {
            f"{c.law_name}·{c.division}" if c.division else c.law_name
            for c in articles
        }
    )
    level_counts = dict(Counter(c.level or "未标注" for c in articles).most_common())
    in_force_count = sum(1 for c in articles if c.in_force)
    versions = sorted({c.version for c in articles if c.version})

    manifest = {
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "embedding_provider": embedder.provider,
        "embedding_model": embedder.model_name,
        "embedding_warning": warning,
        "law_count": len(law_ids),
        "article_count": len(articles),
        "chunk_count": total,
        "level_counts": level_counts,
        "in_force_count": in_force_count,
        "expired_count": len(articles) - in_force_count,
        "version_count": len(versions),
        "laws": laws,
        "law_titles": law_titles,
        "source": read_source(settings),
    }
    _write_manifest(manifest, settings)
    return manifest


def get_status(settings: Settings | None = None) -> KnowledgeBaseStatus:
    """读取知识库当前状态。"""
    settings = settings or get_settings()
    # 状态接口只描述配置，不构造真实模型：语义模型加载会阻塞请求导致页面一直转圈。
    provider, model_name, warning = describe_embedder(settings)
    manifest = read_manifest(settings)

    try:
        cnt = chroma_store.count(settings)
        available = True
        if cnt == 0:
            status = "empty"
            message = "知识库为空。请先运行数据获取脚本并重建索引以导入法律条文。"
        else:
            status = "ready"
            message = (
                f"知识库可用：已导入 {manifest.get('law_count', 0)} 部法律、"
                f"共 {manifest.get('article_count', 0)} 条条文。"
            )
    except chroma_store.ChromaUnavailable as exc:
        cnt = 0
        available = False
        status = "unavailable"
        message = str(exc)

    # 索引是用 manifest 记录的嵌入器建的；若与当前配置不一致，查询向量空间会
    # 与库内向量不匹配，且维度可能相同而不报错，必须显式告警。
    manifest_provider = str(manifest.get("embedding_provider", ""))
    manifest_model = str(manifest.get("embedding_model", ""))
    # 兼容旧版 manifest 把本地绝对路径当模型名写入的情况：同一模型不算不一致。
    mismatch = bool(cnt) and (
        manifest_provider != provider
        or not same_model_reference(settings, model_name, manifest_model)
    )
    if mismatch:
        detail = (
            f"当前嵌入配置为 {provider}/{model_name}，"
            f"但索引由 {manifest_provider}/{manifest_model} 构建。"
            "请重建索引后再使用语义检索，否则召回结果不可靠。"
        )
        warning = f"{warning} {detail}".strip()

    return KnowledgeBaseStatus(
        available=available,
        collection_count=cnt,
        status=status,  # type: ignore[arg-type]
        embedding_provider=provider,
        embedding_model=model_name,
        embedding_available=(warning == ""),
        embedding_message=warning,
        embedding_mismatch=mismatch,
        law_count=int(manifest.get("law_count", 0)),
        article_count=int(manifest.get("article_count", 0)),
        chunk_count=int(manifest.get("chunk_count", cnt)),
        level_counts=dict(manifest.get("level_counts", {})),
        in_force_count=int(manifest.get("in_force_count", 0)),
        expired_count=int(manifest.get("expired_count", 0)),
        laws=list(manifest.get("laws", [])),
        manifest=manifest,
        message=message,
    )