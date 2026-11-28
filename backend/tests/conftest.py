"""pytest 公共配置：为每个测试隔离数据目录，避免污染真实库与索引。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("LAWS_DATA_DIR", str(tmp_path / "law_data"))
    monkeypatch.setenv("LAW_INDEX_MANIFEST", str(tmp_path / "manifest.json"))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")

    from app import config as app_config
    from app.config import refresh_base_settings

    monkeypatch.setattr(
        app_config, "RUNTIME_SETTINGS_FILE", tmp_path / "runtime_settings.json"
    )
    refresh_base_settings()
    from app import database

    database._initialized = False
    database.init_db(force=True)
    yield
    refresh_base_settings()
    database._initialized = False