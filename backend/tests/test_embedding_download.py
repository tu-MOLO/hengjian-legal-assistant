"""嵌入模型下载状态机与索引配置一致性检测测试。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.rag import embedding_download_job, indexer


def test_download_api_returns_status(isolated_env):
    with TestClient(app) as client:
        resp = client.get("/api/knowledge/embedding/download/status")
        assert resp.status_code == 200
        assert resp.json()["status"] in ("idle", "succeeded", "failed")


def test_dependencies_are_installed_automatically(isolated_env, monkeypatch):
    """依赖缺失时由后台任务自动安装，不再要求用户手动 pip。"""
    state = embedding_download_job.get_state()
    assert state["status"] in ("idle", "succeeded", "failed")

    ready, hint = embedding_download_job._dependency_ready()
    if not ready:
        assert "自动安装" in hint

    # 屏蔽真实 pip：自动安装应使用当前解释器，并把失败原因回传。
    calls: list[list[str]] = []

    class _Result:
        returncode = 0
        stderr = ""
        stdout = ""

    def _fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _Result()

    monkeypatch.setattr(embedding_download_job.subprocess, "run", _fake_run)
    monkeypatch.setattr(embedding_download_job, "_missing_dependencies", lambda: [])
    embedding_download_job._install_dependencies()
    assert calls
    assert calls[0][:3] == [embedding_download_job.sys.executable, "-m", "pip"]
    assert "sentence-transformers==3.3.1" in calls[0]


def test_status_does_not_load_semantic_model(isolated_env, monkeypatch):
    """状态接口不得构造 SentenceTransformer，否则进入知识库页会阻塞卡住。"""
    from app.config import get_settings
    from app.services.rag import embeddings

    settings = get_settings()
    settings = settings.model_copy(
        update={"embedding_provider": "sentence_transformers", "embedding_model": "BAAI/bge-small-zh-v1.5"}
    )

    def _forbid(*args, **kwargs):
        raise AssertionError("状态查询不应加载真实模型")

    monkeypatch.setattr(embeddings, "_build_embedder", _forbid)
    provider, model, warning = embeddings.describe_embedder(settings)
    assert provider == "sentence_transformers"
    assert model == "BAAI/bge-small-zh-v1.5"
    # 未下载/缺依赖时给出提示而不抛错、不加载。
    assert warning


def test_embedding_mismatch_detected(isolated_env, monkeypatch):
    """有向量且 manifest 与配置不一致时标记告警，状态接口不得 500。"""
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(indexer.chroma_store, "count", lambda _: 100)
    indexer._write_manifest(
        {
            "embedding_provider": "hash",
            "embedding_model": "hash-ngram-999",
        },
        settings,
    )

    status = indexer.get_status(settings)
    assert status.embedding_mismatch is True
    assert "当前嵌入配置为" in status.embedding_message
    assert "索引由" in status.embedding_message

    with TestClient(app) as client:
        resp = client.get("/api/knowledge/status")
        assert resp.status_code == 200
        assert resp.json()["embedding_mismatch"] is True


def test_local_path_in_manifest_matches_config(isolated_env, monkeypatch):
    """旧版 manifest 写入本地模型路径时，不应误报索引与模型不一致。"""
    from pathlib import Path

    from app.config import get_settings

    settings = get_settings()
    local_dir = Path(settings.chroma_dir).parent / "embedding_models" / "BAAI--bge-small-zh-v1.5"
    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "config.json").write_text("{}", encoding="utf-8")
    semantic_settings = settings.model_copy(
        update={
            "embedding_provider": "sentence_transformers",
            "embedding_model": "BAAI/bge-small-zh-v1.5",
        }
    )
    monkeypatch.setattr(indexer.chroma_store, "count", lambda _: 100)
    indexer._write_manifest(
        {
            "embedding_provider": "sentence_transformers",
            "embedding_model": str(local_dir),
        },
        semantic_settings,
    )

    status = indexer.get_status(semantic_settings)
    assert status.embedding_mismatch is False
