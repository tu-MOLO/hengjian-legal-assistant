"""联网搜索服务：调用与 DeepSeek ``/v1/tools/search`` 同约定的搜索接口。

自定义服务只要实现同一请求/响应约定即可接入；返回结果会先做字段归一化与长度截断，
避免把不可信的网页内容不加处理地塞回模型上下文。
"""
from __future__ import annotations

from typing import Any

import httpx

from ..config import Settings

MAX_QUERY_CHARS = 128
MAX_TITLE_CHARS = 200
MAX_URL_CHARS = 500
MAX_SNIPPET_CHARS = 400
MAX_CONTENT_CHARS = 1200
MAX_RESULTS = 10


class WebSearchError(Exception):
    """联网搜索失败，``message`` 可直接展示给用户。"""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _text(value: Any, limit: int = 0) -> str:
    text = str(value or "").strip()
    return text[:limit] if limit and len(text) > limit else text


def normalize_result(item: Any) -> dict[str, str]:
    """把不同搜索服务的常见字段名归一化为统一结构。"""
    if not isinstance(item, dict):
        return {
            "title": "",
            "url": "",
            "snippet": "",
            "content": "",
            "site_name": "",
            "date": "",
        }
    content = _text(item.get("content"), MAX_CONTENT_CHARS)
    snippet = _text(
        item.get("snippet")
        or item.get("summary")
        or item.get("description")
        or content,
        MAX_SNIPPET_CHARS,
    )
    return {
        "title": _text(item.get("title") or item.get("name"), MAX_TITLE_CHARS),
        "url": _text(item.get("url") or item.get("link"), MAX_URL_CHARS),
        "snippet": snippet,
        "content": content,
        "site_name": _text(item.get("site_name") or item.get("source"), 100),
        "date": _text(item.get("date") or item.get("published_at"), 40),
    }


def _endpoint(base_url: str) -> str:
    """拼接搜索地址：默认追加 /tools/search，也允许直接填写完整搜索地址。"""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise WebSearchError("未配置联网搜索接口地址")
    if url.endswith("/tools/search") or url.endswith("/search"):
        return url
    return f"{url}/tools/search"


async def search_web(
    query: str,
    *,
    settings: Settings,
    count: int | None = None,
) -> list[dict[str, str]]:
    """执行一次联网搜索，返回归一化后的结果列表。

    失败时抛出 :class:`WebSearchError`，由调用方决定降级方式。
    """
    keyword = _text(query, MAX_QUERY_CHARS)
    if not keyword:
        raise WebSearchError("搜索关键词为空")

    try:
        limit = int(count if count is not None else settings.web_search_count)
    except (TypeError, ValueError):
        limit = settings.web_search_count
    limit = max(1, min(MAX_RESULTS, limit))

    headers = {"Content-Type": "application/json"}
    if settings.web_search_api_key:
        headers["Authorization"] = f"Bearer {settings.web_search_api_key}"
    body = {"query": keyword, "count": limit, "need_content": True}

    try:
        async with httpx.AsyncClient(timeout=settings.web_search_timeout) as client:
            endpoint = _endpoint(settings.web_search_base_url)
            resp = await client.post(endpoint, json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException as exc:
        raise WebSearchError("联网搜索超时，请稍后重试") from exc
    except httpx.HTTPStatusError as exc:
        raise WebSearchError(f"联网搜索接口返回 HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise WebSearchError("联网搜索网络异常，请检查接口地址与网络") from exc
    except ValueError as exc:
        raise WebSearchError("联网搜索返回内容无法解析") from exc

    items: Any = []
    if isinstance(data, dict):
        items = data.get("results") or data.get("data") or []
    if not isinstance(items, list):
        raise WebSearchError("联网搜索返回格式不符合约定")
    return [normalize_result(item) for item in items[:limit]]


__all__ = ["WebSearchError", "normalize_result", "search_web"]
