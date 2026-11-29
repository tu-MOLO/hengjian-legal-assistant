"""工作台概览接口。"""
from __future__ import annotations

from fastapi import APIRouter

from .. import repository
from ..config import get_settings, list_model_profiles
from ..services.rag import indexer

router = APIRouter(prefix="/api/dashboard", tags=["工作台"])


@router.get("")
def dashboard() -> dict:
    settings = get_settings()
    reviews = repository.list_review_rows()
    sessions = repository.list_session_rows()
    kb = indexer.get_status(settings)
    profiles, _ = list_model_profiles()

    return {
        "review_count": len(reviews),
        "model_profile_count": len(profiles),
        "session_count": len(sessions),
        "knowledge": {
            "available": kb.available,
            "status": kb.status,
            "law_count": kb.law_count,
            "article_count": kb.article_count,
            "message": kb.message,
        },
        "model": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
        },
    }