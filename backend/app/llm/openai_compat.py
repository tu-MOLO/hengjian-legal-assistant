"""OpenAI 兼容接口客户端。

统一处理超时、限流、网络错误和非法返回格式，并尽量要求 JSON 模式。
兼容绝大多数 OpenAI 兼容网关（如 vLLM、DashScope、DeepSeek、Ollama 等）。
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from ..config import Settings
from .base import LLMClient, LLMError, LLMResult

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)


def extract_json(raw: str) -> dict[str, Any]:
    """从模型文本输出中尽力提取 JSON 对象。"""
    if not raw or not raw.strip():
        raise LLMError("invalid_response", "模型返回为空")

    text = raw.strip()
    # 1) 直接解析
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
        if isinstance(obj, list):
            return {"items": obj}
    except json.JSONDecodeError:
        pass

    # 2) 代码块
    m = _JSON_BLOCK_RE.search(text)
    if m:
        try:
            obj = json.loads(m.group(1))
            return obj if isinstance(obj, dict) else {"items": obj}
        except json.JSONDecodeError:
            pass

    # 3) 截取首个 { 到末个 }
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    raise LLMError("invalid_response", "模型返回无法解析为 JSON 对象")


class OpenAICompatClient(LLMClient):
    """OpenAI Chat Completions 兼容客户端。"""

    display_name = "OpenAI 兼容接口"
    is_mock = False

    def __init__(self, settings: Settings):
        self.settings = settings
        self._base = (settings.llm_base_url or "").rstrip("/")
        self._model = settings.llm_model
        self._api_key = settings.llm_api_key
        self._temperature = settings.llm_temperature
        self._timeout = settings.llm_timeout

    def available(self) -> bool:
        return bool(self._base and self._api_key and self._model)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self._base}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(url, headers=self._headers(), json=payload)
        except httpx.TimeoutException as exc:
            raise LLMError("timeout", f"模型请求超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise LLMError("network", f"网络连接失败：{exc}") from exc

        if resp.status_code == 429:
            raise LLMError("rate_limit", "模型服务限流（429），请稍后重试")
        if resp.status_code >= 500:
            raise LLMError("network", f"模型服务端错误（{resp.status_code}）")
        if resp.status_code >= 400:
            detail = _safe_error(resp)
            raise LLMError("invalid_response", f"模型接口返回错误（{resp.status_code}）：{detail}")

        try:
            return resp.json()
        except ValueError as exc:
            raise LLMError("invalid_response", "模型接口返回非 JSON 响应") from exc

    async def generate_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,
    ) -> LLMResult:
        if not self.available():
            raise LLMError("unavailable", "模型未就绪：接口地址、密钥或模型名称缺失")

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        base_payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
        }

        # 优先尝试 JSON 模式，不支持时降级重试
        data = await self._post({**base_payload, "response_format": {"type": "json_object"}})
        content = _extract_content(data)
        if content is None:
            data = await self._post(base_payload)
            content = _extract_content(data)
        if content is None:
            raise LLMError("invalid_response", "模型返回缺少 choices[0].message.content")

        parsed = extract_json(content)
        model_name = data.get("model", self._model) if isinstance(data, dict) else self._model
        return LLMResult(data=parsed, raw=content, model=model_name, from_mock=False)


def _extract_content(data: dict[str, Any]) -> str | None:
    try:
        choices = data.get("choices")
        if not choices:
            return None
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        # 部分接口返回分段内容
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict)]
            return "".join(parts) or None
        return None
    except (AttributeError, IndexError, TypeError):
        return None


def _safe_error(resp: httpx.Response) -> str:
    """提取错误信息但避免泄露密钥或过长内容。"""
    try:
        body = resp.json()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                return str(err.get("message", ""))[:300]
            if isinstance(err, str):
                return err[:300]
            return str(body.get("message", ""))[:300]
    except ValueError:
        pass
    return resp.text[:300]