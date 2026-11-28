"""模型调用层统一抽象。

业务代码只依赖 :class:`LLMClient` 接口，不感知底层是 OpenAI 兼容接口还是模拟模型。
更换模型地址 / 名称 / 密钥时，只需调整配置，无需改动合同审查、法律咨询或 RAG 业务代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

ErrorKind = Literal[
    "timeout", "rate_limit", "network", "invalid_response", "unavailable", "unknown"
]


class LLMError(Exception):
    """模型调用统一异常。"""

    def __init__(self, kind: ErrorKind, message: str):
        self.kind = kind
        self.message = message
        super().__init__(f"[{kind}] {message}")


@dataclass
class LLMResult:
    """模型调用结果。"""

    data: dict[str, Any]
    raw: str
    model: str
    from_mock: bool = False


@dataclass
class ToolCall:
    """模型发起的一次工具调用。"""

    id: str
    name: str
    arguments: str  # JSON 文本


@dataclass
class LLMEvent:
    """流式响应事件。

    ``kind`` 为 ``thinking`` 时是思考增量，``content`` 时是正文增量，
    ``done`` 是唯一且最后一条事件；模型发起工具调用时 ``done.tool_calls`` 非空。
    """

    kind: Literal["thinking", "content", "tool_calls", "done"]
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    from_mock: bool = False


class LLMClient(ABC):
    """模型客户端接口。"""

    #: 展示用名称
    display_name: str = "unknown"
    #: 是否为模拟模型（用于页面对比与提示）
    is_mock: bool = False

    @abstractmethod
    async def generate_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,
    ) -> LLMResult:
        """生成结构化 JSON 输出。

        :param task: 任务类型标识（contract_review / consultation），供模拟模型分支使用。
        :param system: 系统提示词。
        :param user: 用户提示词。
        :param payload: 结构化输入（模拟模型依据此生成结果；真实模型可忽略）。
        """

    @abstractmethod
    def chat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        task: str = "",
        payload: dict[str, Any] | None = None,
    ) -> AsyncIterator[LLMEvent]:
        """流式对话，按到达顺序产出思考 / 正文 / 结束事件。"""

    @abstractmethod
    def generate_json_stream(
        self,
        *,
        task: str,
        system: str,
        user: str,
        payload: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """流式产出 JSON 文本增量，拼接后可被 :func:`extract_json` 解析。"""

    def available(self) -> bool:
        """是否具备调用条件（例如密钥已配置）。"""
        return True