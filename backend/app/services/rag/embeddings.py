"""可配置的轻量级中文嵌入器。

默认提供纯离线的 Hash 字符 n-gram 嵌入（无需下载，保证系统可运行）；
同时支持 sentence-transformers 中文模型（如 BAAI/bge-small-zh-v1.5），
下载或加载失败时自动降级并给出明确提示，且保留更换嵌入模型的能力。
"""
from __future__ import annotations

import hashlib
import importlib.util
import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np

from ...config import Settings

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+")


class Embedder(Protocol):
    provider: str
    model_name: str

    def embed(self, text: str) -> list[float]: ...

    def embed_many(self, texts: list[str]) -> list[list[float]]: ...


def _is_cjk(s: str) -> bool:
    return all("\u4e00" <= ch <= "\u9fff" for ch in s)


class HashEmbedder:
    """纯离线字符 n-gram 哈希嵌入。

    对中文取字 + 连续二字（bigram），对英文/数字取词，哈希到固定维度并做 sublinear + L2 归一化。
    虽非深度语义模型，但在法律条文关键词检索场景下能反映显著的文字重叠，且完全离线可复现。
    """

    provider = "hash"

    def __init__(self, dim: int = 512):
        self.dim = max(64, int(dim))
        self.model_name = f"hash-ngram-{self.dim}"

    def _tokens(self, text: str) -> list[str]:
        toks: list[str] = []
        for m in _TOKEN_RE.finditer(text.lower()):
            s = m.group()
            if _is_cjk(s):
                for i, ch in enumerate(s):
                    toks.append(ch)
                    if i + 1 < len(s):
                        toks.append(s[i : i + 2])
            else:
                toks.append(s)
        return toks

    def embed(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        for tok in self._tokens(text or ""):
            h = int.from_bytes(hashlib.md5(tok.encode("utf-8")).digest()[:4], "little")
            vec[h % self.dim] += 1.0
        np.log1p(vec, out=vec)
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class SentenceTransformerEmbedder:
    """基于 sentence-transformers 的中文嵌入模型。"""

    provider = "sentence_transformers"

    def __init__(self, model_name: str, load_path: str | None = None):
        from sentence_transformers import SentenceTransformer  # 延迟导入

        # model_name 保留用户配置的逻辑名用于匹配与展示，实际从已下载的本地目录加载，
        # 避免每次请求按仓库名重新联网解析。
        self.model_name = model_name
        self._model = SentenceTransformer(load_path or model_name)

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        arr = self._model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True
        )
        return [row.tolist() for row in np.asarray(arr)]


class EmbeddingProviderError(Exception):
    pass


_ST_PROVIDERS = ("sentence_transformers", "st", "bge", "sbert")


def _local_model_path(settings: Settings, model_name: str) -> str | None:
    """返回已下载模型的本地目录；未下载返回 None。"""
    if not model_name:
        return None
    root = Path(settings.chroma_dir).parent / "embedding_models"
    # 同时兼容逻辑仓库名（BAAI/xxx）与直接配置的本地绝对路径。
    candidates = [Path(model_name), root / model_name.replace("/", "--").replace("\\", "--")]
    for candidate in candidates:
        if candidate.is_dir() and (candidate / "config.json").exists():
            return str(candidate)
    return None


def same_model_reference(settings: Settings, configured: str, recorded: str) -> bool:
    """判断索引清单记录的模型与当前配置是否指向同一模型。

    旧版本下载任务会把本地绝对路径写进 manifest，新版本写逻辑仓库名；
    两者指向同一已下载目录时视为一致，避免知识库页误报索引不匹配。
    """
    if not configured or not recorded:
        return False
    if configured == recorded:
        return True
    local = _local_model_path(settings, configured)
    if local is None:
        return False
    try:
        return Path(recorded).resolve() == Path(local).resolve()
    except OSError:
        return False


@lru_cache(maxsize=6)
def _build_embedder(provider: str, model_name: str, dim: int, load_path: str | None = None) -> Embedder:
    """按配置构建并复用嵌入器。

    键包含 provider/model/load_path/dim，切换模型会自然得到新实例；构建失败会抛异常，
    因此不会被缓存，用户修复依赖或模型后可立即重试。SentenceTransformer 首次
    加载仍慢，但此后所有检索与索引复用同一实例。
    """
    if provider in _ST_PROVIDERS:
        return SentenceTransformerEmbedder(model_name, load_path)
    return HashEmbedder(dim)


def describe_embedder(settings: Settings) -> tuple[str, str, str]:
    """轻量描述当前嵌入配置，不加载模型，供状态接口使用。

    返回 (provider, model_name, warning)。语义模型只检查依赖与本地文件是否就绪，
    不触发 SentenceTransformer 构造，避免进入知识库页时阻塞请求。
    """
    provider = (settings.embedding_provider or "hash").lower()
    if provider not in _ST_PROVIDERS:
        return "hash", f"hash-ngram-{settings.embedding_dim}", ""

    model_name = settings.embedding_model or ""
    missing = [
        name
        for name in ("sentence_transformers", "torch", "transformers")
        if importlib.util.find_spec(name) is None
    ]
    if missing:
        return provider, model_name, "缺少依赖：" + "、".join(missing) + "，请在模型设置中自动配置环境。"
    if _local_model_path(settings, model_name) is None:
        return provider, model_name, f"嵌入模型 {model_name} 尚未下载，请在模型设置中下载并重建索引。"
    return provider, model_name, ""


def create_embedder(settings: Settings) -> tuple[Embedder, str]:
    """创建嵌入器。返回 (embedder, 提示信息)。

    若配置为 sentence_transformers 但依赖或模型不可用，则降级为 Hash 嵌入并返回提示，
    不阻断系统运行，同时保留用户更换嵌入模型的能力。
    """
    provider = (settings.embedding_provider or "hash").lower()
    load_path = _local_model_path(settings, settings.embedding_model) if provider in _ST_PROVIDERS else None
    try:
        return _build_embedder(provider, settings.embedding_model, settings.embedding_dim, load_path), ""
    except Exception as exc:
        if provider in _ST_PROVIDERS:
            msg = (
                f"嵌入模型 {settings.embedding_model} 加载失败（{type(exc).__name__}），"
                "已临时降级为本地 Hash 嵌入。请在模型设置中选择可用嵌入模型或确认已安装 sentence-transformers。"
            )
            return HashEmbedder(settings.embedding_dim), msg
        raise