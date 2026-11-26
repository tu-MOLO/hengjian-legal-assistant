"""索引构建与知识库状态检查。

提供内容库初始化、重建索引与状态读取，供脚本和 API 复用。
manifest 记录真实导入来源与数量，绝不虚构文档数量。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ...config import Settings, get_settings
from ...schemas import KnowledgeBaseStatus, LawChunk
from . import chroma_store
from .embeddings import create_embedder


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


def build_index(settings: Settings | None = None) -> dict:
    """读取 chunks.jsonl 并重建 ChromaDB 索引，返回 manifest。"""
    settings = settings or get_settings()
    chunks = load_chunks(settings)
    if not chunks:
        raise ValueError("未找到可索引的条文数据，请先运行数据获取脚本生成 chunks.jsonl。")

    embedder, warning = create_embedder(settings)
    embeddings = embedder.embed_many([c.text for c in chunks])

    chroma_store.reset_collection(settings)
    total = chroma_store.add_chunks(chunks, embeddings, settings=settings)

    laws = sorted({c.law_name for c in chunks})
    manifest = {
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "embedding_provider": embedder.provider,
        "embedding_model": embedder.model_name,
        "embedding_warning": warning,
        "law_count": len(laws),
        "article_count": total,
        "laws": laws,
        "source": read_source(settings),
    }
    _write_manifest(manifest, settings)
    return manifest


def get_status(settings: Settings | None = None) -> KnowledgeBaseStatus:
    """读取知识库当前状态。"""
    settings = settings or get_settings()
    embedder, warning = create_embedder(settings)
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
                f"知识库可用：已导入 {manifest.get('law_count', 0)} 部法律、共 {cnt} 条条文。"
            )
    except chroma_store.ChromaUnavailable as exc:
        cnt = 0
        available = False
        status = "unavailable"
        message = str(exc)

    return KnowledgeBaseStatus(
        available=available,
        collection_count=cnt,
        status=status,  # type: ignore[arg-type]
        embedding_provider=embedder.provider,
        embedding_model=embedder.model_name,
        embedding_available=(warning == ""),
        embedding_message=warning,
        law_count=int(manifest.get("law_count", 0)),
        article_count=cnt,
        laws=list(manifest.get("laws", [])),
        manifest=manifest,
        message=message,
    )