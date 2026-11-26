"""FastAPI 应用入口。"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import ensure_dirs, get_settings
from .database import init_db
from .routers import consultation, contracts, dashboard, knowledge
from .routers import settings as settings_router

app = FastAPI(
    title="轻量化合同审查与法律咨询辅助系统",
    description="面向中小律所的合同风险审查、法律咨询与 RAG 法律法规检索辅助系统（仅提供辅助意见）。",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _router in (
    dashboard.router,
    contracts.router,
    consultation.router,
    knowledge.router,
    settings_router.router,
):
    app.include_router(_router)


@app.on_event("startup")
def _on_startup() -> None:
    ensure_dirs()
    init_db()


@app.get("/api/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "legal-assistant",
        "llm_provider": settings.llm_provider,
        "embedding_provider": settings.embedding_provider,
    }


# 若已构建前端产物，则在同一服务下托管（便于单进程启动演示）
_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    _assets = _dist / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> FileResponse:
        candidate = _dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")

else:

    @app.get("/")
    def root() -> JSONResponse:
        return JSONResponse(
            {
                "service": "轻量化合同审查与法律咨询辅助系统",
                "docs": "/docs",
                "message": "后端已启动。请通过 Vite 开发服务器访问前端，或先执行前端构建。",
            }
        )