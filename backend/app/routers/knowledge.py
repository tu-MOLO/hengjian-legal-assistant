"""法律知识库（RAG）相关接口：状态、重建索引、检索预览。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..config import get_settings
from ..schemas import (
    EmbeddingDownloadRequest,
    EmbeddingDownloadStatus,
    KnowledgeBaseStatus,
    KnowledgeRebuildStatus,
    RetrievalRequest,
    RetrievedArticle,
)
from ..services.rag import embedding_download_job, indexer, rebuild_job
from ..services.rag.retriever import RetrievalError, retrieve

router = APIRouter(prefix="/api/knowledge", tags=["法律知识库"])


@router.get("/status", response_model=KnowledgeBaseStatus)
def status() -> KnowledgeBaseStatus:
    return indexer.get_status(get_settings())


@router.post("/rebuild", response_model=KnowledgeRebuildStatus)
def rebuild() -> KnowledgeRebuildStatus:
    """启动后台重建任务，立即返回任务状态；通过 /rebuild/status 轮询进度。"""
    return KnowledgeRebuildStatus(**rebuild_job.start(get_settings()))


@router.get("/rebuild/status", response_model=KnowledgeRebuildStatus)
def rebuild_status() -> KnowledgeRebuildStatus:
    return KnowledgeRebuildStatus(**rebuild_job.get_state())


@router.post("/embedding/download", response_model=EmbeddingDownloadStatus)
def download_embedding(req: EmbeddingDownloadRequest) -> EmbeddingDownloadStatus:
    """后台下载语义嵌入模型，完成后自动重建索引。"""
    return EmbeddingDownloadStatus(
        **embedding_download_job.start(req.model, get_settings())
    )


@router.get("/embedding/download/status", response_model=EmbeddingDownloadStatus)
def download_embedding_status() -> EmbeddingDownloadStatus:
    return EmbeddingDownloadStatus(**embedding_download_job.get_state())


@router.post("/search", response_model=list[RetrievedArticle])
def search(req: RetrievalRequest) -> list[RetrievedArticle]:
    settings = get_settings()
    try:
        return retrieve(
            req.query,
            top_k=req.top_k,
            score_threshold=req.score_threshold,
            law_name=req.law_name,
            level=req.level,
            region=req.region,
            in_force_only=req.in_force_only,
            settings=settings,
        )
    except RetrievalError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc