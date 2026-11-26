"""模型调用层统一抽象。

业务代码只依赖 :class:`LLMClient` 接口，不感知底层是 OpenAI 兼容接口还是模拟模型。
更换模型地址 / 名称 / 密钥时，只需调整配置，无需改动合同审查、法律咨询或 RAG 业务代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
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

    def available(self) -> bool:
        """是否具备调用条件（例如密钥已配置）。"""
        return True