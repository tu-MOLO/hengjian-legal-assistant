"""法律知识库（RAG）相关接口：状态、重建索引、检索预览。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..config import get_settings
from ..schemas import KnowledgeBaseStatus, RetrievalRequest, RetrievedArticle
from ..services.rag import indexer
from ..services.rag.retriever import RetrievalError, retrieve

router = APIRouter(prefix="/api/knowledge", tags=["法律知识库"])


@router.get("/status", response_model=KnowledgeBaseStatus)
def status() -> KnowledgeBaseStatus:
    return indexer.get_status(get_settings())


@router.post("/rebuild", response_model=KnowledgeBaseStatus)
def rebuild() -> KnowledgeBaseStatus:
    settings = get_settings()
    try:
        indexer.build_index(settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - 需把真实错误反馈给用户
        raise HTTPException(
            status_code=500, detail=f"重建索引失败：{type(exc).__name__}: {exc}"
        ) from exc
    return indexer.get_status(settings)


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