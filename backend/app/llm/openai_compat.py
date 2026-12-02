"""OpenAI 兼容接口客户端。

统一处理超时、限流、网络错误和非法返回格式，并尽量要求 JSON 模式。
兼容绝大多数 OpenAI 兼容网关（如 vLLM、DashScope、DeepSeek、Ollama 等）。
"""
from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ..config import Settings
from .base import LLMClient, LLMEvent, LLMError, LLMResult, ToolCall

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)

# 不同兼容网关对思考内容的字段名不统一：DeepSeek 用 reasoning_content，
# Ollama 用 reasoning；这里统一提取，供前端展示思维链。
_REASONING_KEYS = ("reasoning_content", "reasoning", "thinking")


def _extract_reasoning(delta: dict[str, Any]) -> str:
    for key in _REASONING_KEYS:
        value = delta.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


class _JsonModeUnsupported(Exception):
    """JSON 模式被服务端拒绝（400），用于降级重试。"""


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
        require_key = getattr(self.settings, "llm_require_key", True)
        return bool(self._base and self._model and (self._api_key or not require_key))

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
        payload: dict[str, Any] | None = None,  # 仅接口兼容保留，真实模型不使用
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

    # ------------------------------------------------------------------
    # 流式能力
    # ------------------------------------------------------------------
    async def chat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        task: str = "",
        payload: dict[str, Any] | None = None,
    ) -> AsyncIterator[LLMEvent]:
        if not self.available():
            raise LLMError("unavailable", "模型未就绪：接口地址、密钥或模型名称缺失")

        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
            "stream": True,
        }
        if tools:
            body["tools"] = tools

        # 工具调用按 index 分段到达，需拼接 id/name/arguments
        tool_acc: dict[int, dict[str, str]] = {}
        async for delta in self._iter_deltas(body):
            reasoning = _extract_reasoning(delta)
            if reasoning:
                yield LLMEvent(kind="thinking", text=reasoning, model=self._model)

            content = delta.get("content")
            if isinstance(content, str) and content:
                yield LLMEvent(kind="content", text=content, model=self._model)

            for raw_tc in delta.get("tool_calls") or []:
                if not isinstance(raw_tc, dict):
                    continue
                index = raw_tc.get("index", 0)
                if not isinstance(index, int):
                    index = 0
                slot = tool_acc.setdefault(index, {"id": "", "name": "", "arguments": ""})
                call_id = raw_tc.get("id")
                if isinstance(call_id, str) and call_id:
                    slot["id"] = call_id
                function = raw_tc.get("function") or {}
                name = function.get("name")
                if isinstance(name, str) and name:
                    slot["name"] = name
                arguments = function.get("arguments")
                if isinstance(arguments, str) and arguments:
                    slot["arguments"] += arguments

        tool_calls = [
            ToolCall(
                id=slot["id"] or f"call_{index}",
                name=slot["name"],
                arguments=slot["arguments"] or "{}",
            )
            for index, slot in sorted(tool_acc.items())
            if slot["name"]
        ]
        yield LLMEvent(kind="done", tool_calls=tool_calls, model=self._model)

    async def generate_json_stream(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,  # 仅接口兼容保留，真实模型不使用
    ) -> AsyncIterator[str]:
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
            "stream": True,
        }

        parts: list[str] = []

        try:
            async for chunk in self._content_stream(
                {**base_payload, "response_format": {"type": "json_object"}}, json_mode=True
            ):
                parts.append(chunk)
                yield chunk
            return
        except _JsonModeUnsupported:
            pass

        try:
            async for chunk in self._content_stream(base_payload):
                parts.append(chunk)
                yield chunk
            return
        except LLMError:
            if parts:
                # 已输出过内容：若拼接后仍是完整 JSON 则视为成功，避免再次追加；
                # 否则明确失败，绝不拼接一次完整结果造成重复或损坏。
                try:
                    extract_json("".join(parts))
                except LLMError as exc:
                    raise LLMError("stream_interrupted", "流式响应中断，请重试") from exc
                return

        result = await self.generate_json(task=task, system=system, user=user, payload=payload)
        parts.append(result.raw)
        yield result.raw

    async def _content_stream(
        self, body: dict[str, Any], *, json_mode: bool = False
    ) -> AsyncIterator[str]:
        async for delta in self._iter_deltas(body, json_mode=json_mode):
            text = delta.get("content")
            if isinstance(text, str) and text:
                yield text

    async def _iter_deltas(
        self, body: dict[str, Any], *, json_mode: bool = False
    ) -> AsyncIterator[dict[str, Any]]:
        """按 SSE 解析 delta；响应非事件流时降级为一次性整体内容。"""
        url = f"{self._base}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST", url, headers=self._headers(), json=body
                ) as resp:
                    if resp.status_code >= 400:
                        raw = await resp.aread()
                        detail = _safe_error_text(raw.decode("utf-8", errors="replace"))
                        if json_mode and resp.status_code == 400:
                            raise _JsonModeUnsupported(detail)
                        _raise_status(resp.status_code, detail)

                    content_type = (resp.headers.get("content-type") or "").lower()
                    if "text/event-stream" not in content_type:
                        raw = await resp.aread()
                        whole = _loads_json(raw)
                        content = _extract_content(whole)
                        if content is None:
                            raise LLMError(
                                "invalid_response", "模型返回缺少 choices[0].message.content"
                            )
                        fallback: dict[str, Any] = {"content": content}
                        choices = whole.get("choices") or []
                        if choices and isinstance(choices[0], dict):
                            message = choices[0].get("message") or {}
                            if isinstance(message, dict):
                                reasoning = _extract_reasoning(message)
                                if reasoning:
                                    fallback["reasoning"] = reasoning
                        yield fallback
                        return

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        chunk = line[len("data:") :].strip()
                        if not chunk:
                            continue
                        if chunk == "[DONE]":
                            return
                        try:
                            obj = json.loads(chunk)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(obj, dict):
                            continue
                        choices = obj.get("choices") or []
                        if not choices or not isinstance(choices[0], dict):
                            continue
                        delta = choices[0].get("delta") or {}
                        if isinstance(delta, dict) and delta:
                            yield delta
        except _JsonModeUnsupported:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("timeout", f"模型请求超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise LLMError("network", f"网络连接失败：{exc}") from exc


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


def _loads_json(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise LLMError("invalid_response", "模型接口返回非 JSON 响应") from exc
    return data if isinstance(data, dict) else {}


def _raise_status(status: int, detail: str) -> None:
    if status == 429:
        raise LLMError("rate_limit", "模型服务限流（429），请稍后重试")
    if status >= 500:
        raise LLMError("network", f"模型服务端错误（{status}）")
    if status >= 400:
        raise LLMError("invalid_response", f"模型接口返回错误（{status}）：{detail}")


def _safe_error(resp: httpx.Response) -> str:
    """提取错误信息但避免泄露密钥或过长内容。"""
    return _safe_error_text(resp.text)


def _safe_error_text(text: str) -> str:
    try:
        body = json.loads(text)
    except ValueError:
        return text[:300]
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message", ""))[:300]
        if isinstance(err, str):
            return err[:300]
        return str(body.get("message", ""))[:300]
    return text[:300]