"""合同审查 Agent 输出的协议校验。

以 ``prompts/contract_review.schema.json`` 做硬校验；未安装 jsonschema 时退化为字段级检查。
校验失败的处理原则：只让模型修复格式，不重新审查。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "contract_review.schema.json"

OP_VALUES = {
    "replace",
    "delete",
    "insert_before",
    "insert_after",
    "rewrite_block",
    "insert_clause",
    "custom",
}
RISK_LEVELS = {"high", "medium", "low", "info"}
NEW_RISK_REQUIRED = ("clause", "op", "anchor", "revised", "reason", "riskLevel")
LEGACY_RISK_REQUIRED = ("original_text", "description")


def load_schema() -> dict[str, Any]:
    try:
        return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _path_text(path: Any) -> str:
    parts: list[str] = []
    for item in path:
        parts.append(f"[{item}]" if isinstance(item, int) else f".{item}")
    return "".join(parts).lstrip(".") or "(根)"


def _format_error(error: Any) -> str:
    return f"{_path_text(error.absolute_path)}：{error.message}"


def _is_legacy_risk(item: dict[str, Any]) -> bool:
    return "anchor" not in item and "original_text" in item


def looks_legacy(data: Any) -> bool:
    """旧版输出（无编辑指令）走适配层，不触发格式化修复。"""
    if not isinstance(data, dict):
        return False
    risks = data.get("risks")
    if not isinstance(risks, list) or not risks:
        return False
    items = [r for r in risks if isinstance(r, dict)]
    return bool(items) and all(_is_legacy_risk(r) for r in items)


def _manual_validate(data: Any) -> list[str]:
    """jsonschema 不可用时的字段级校验，覆盖关键硬约束。"""
    if not isinstance(data, dict):
        return ["输出不是 JSON 对象"]
    risks = data.get("risks")
    if not isinstance(risks, list):
        return ["risks：必须是数组"]
    errors: list[str] = []
    for i, item in enumerate(risks):
        if not isinstance(item, dict):
            errors.append(f"risks[{i}]：必须是对象")
            continue
        if _is_legacy_risk(item):
            missing = [k for k in LEGACY_RISK_REQUIRED if k not in item]
        else:
            missing = [k for k in NEW_RISK_REQUIRED if k not in item]
        if missing:
            errors.append(f"risks[{i}]：缺少字段 {'、'.join(missing)}")
            continue
        op = item.get("op")
        if op is not None and op not in OP_VALUES:
            errors.append(f"risks[{i}].op：非法取值 {op!r}")
        level = item.get("riskLevel") or item.get("risk_level")
        if level is not None and level not in RISK_LEVELS:
            errors.append(f"risks[{i}].riskLevel：非法取值 {level!r}")
        anchor = item.get("anchor")
        if not _is_legacy_risk(item):
            if not isinstance(anchor, dict) or not str(anchor.get("quote") or "").strip():
                errors.append(f"risks[{i}].anchor.quote：必须为非空字符串")
    return errors


def validate_review_output(data: Any) -> list[str]:
    """返回错误描述列表；空列表表示通过。"""
    if looks_legacy(data):
        return []
    schema = load_schema()
    if not schema:
        return _manual_validate(data)
    try:
        import jsonschema
    except ImportError:  # pragma: no cover - 依赖缺失时退化
        return _manual_validate(data)
    validator = jsonschema.Draft202012Validator(schema)
    errors = [_format_error(e) for e in validator.iter_errors(data)]
    errors.sort()
    return errors


def build_repair_prompt(data: Any, errors: list[str]) -> str:
    """拼接修复轮的 user 内容：原始输出 + 校验错误。"""
    try:
        raw = json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError):
        raw = str(data)
    if len(raw) > 24000:
        raw = raw[:24000] + "…（已截断）"
    lines = ["【上一轮输出】", raw, "", "【schema 校验错误】"]
    lines.extend(f"- {e}" for e in errors[:20])
    lines.append("")
    lines.append("请只修复格式后重新输出完整 JSON。")
    return "\n".join(lines)
