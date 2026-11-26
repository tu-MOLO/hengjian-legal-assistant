"""检查法律知识库状态，可选执行一次检索验证。

用法（在 backend 目录下）：
    python scripts/check_index.py
    python scripts/check_index.py --query "买方逾期付款怎么办"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.services.rag import indexer  # noqa: E402
from app.services.rag.retriever import RetrievalError, retrieve  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="检查知识库状态")
    parser.add_argument("--query", help="可选：执行一次检索以验证")
    parser.add_argument("--top-k", type=int, default=None)
    args = parser.parse_args()

    settings = get_settings()
    status = indexer.get_status(settings)
    print(json.dumps(status.model_dump(), ensure_ascii=False, indent=2))

    if not status.available:
        print("\n知识库不可用。请检查 ChromaDB 安装。")
        sys.exit(1)
    if status.article_count == 0:
        print("\n知识库为空，尚未导入任何法律条文。请先运行 fetch_laws.py。")
        sys.exit(1)

    if args.query:
        try:
            results = retrieve(
                args.query, top_k=args.top_k or settings.retrieval_top_k, settings=settings
            )
        except RetrievalError as exc:
            print(f"\n检索失败：{exc.message}")
            sys.exit(2)
        print(f"\n检索“{args.query}”返回 {len(results)} 条：")
        for art in results:
            print(f"  [{art.score:.3f}] {art.law_name} {art.article_no}：{art.text[:60]}")


if __name__ == "__main__":
    main()