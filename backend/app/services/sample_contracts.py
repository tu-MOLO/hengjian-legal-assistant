"""示例合同：正文与元数据统一从 examples/ 目录加载，不在代码中硬编码。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..enums import ContractType

_EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "examples"
_MANIFEST_PATH = _EXAMPLES_DIR / "samples.json"


@lru_cache(maxsize=1)
def _load_samples() -> tuple[dict, ...]:
    if not _MANIFEST_PATH.is_file():
        raise RuntimeError(f"示例合同清单不存在：{_MANIFEST_PATH}")
    try:
        manifest = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"无法读取示例合同清单：{_MANIFEST_PATH}") from exc

    samples: list[dict] = []
    for item in manifest:
        text_path = _EXAMPLES_DIR / item["file"]
        try:
            text = text_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError(f"无法读取示例合同：{text_path}") from exc
        samples.append(
            {
                "id": item["id"],
                "title": item["title"],
                "contract_type": ContractType(item["contract_type"]).value,
                "description": item["description"],
                "text": text,
            }
        )
    return tuple(samples)


def list_samples() -> list[dict]:
    return [
        {
            "id": sample["id"],
            "title": sample["title"],
            "contract_type": sample["contract_type"],
            "description": sample["description"],
        }
        for sample in _load_samples()
    ]


def get_sample(sample_id: str) -> dict | None:
    for sample in _load_samples():
        if sample["id"] == sample_id:
            return dict(sample)
    return None
