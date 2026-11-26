"""重建法律知识库向量索引。

读取 law_data/chunks.jsonl 并重建 ChromaDB 持久化索引。
用法（在 backend 目录下）：python scripts/build_index.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.services.rag import indexer  # noqa: E402


def main() -> None:
    settings = get_settings()
    print("开始重建法律知识库索引 ...")
    try:
        manifest = indexer.build_index(settings)
    except ValueError as exc:
        print(f"重建失败：{exc}")
        sys.exit(2)
    except Exception as exc:  # noqa: BLE001
        print(f"重建失败：{type(exc).__name__}: {exc}")
        sys.exit(3)
    print("索引构建完成：")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()