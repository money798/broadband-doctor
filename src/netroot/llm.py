"""LLM 客户端：重试、超时、用量与成本统计。

刻意不封装成"一行调用"的框架：Agent 循环需要自己拿到 tool_calls、
自己决定何时停止，这层只做"可靠的单次调用"。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from .config import Settings


@dataclass
class ChatResult:
    content: str
    tool_calls: list[Any] = field(default_factory=list)
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    cost_yuan: float = 0.0
    raw_message: dict = field(default_factory=dict)


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=45.0,
            max_retries=0,  # 重试自己控制，便于记录
        )

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> ChatResult:
        kwargs: dict = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": (
                self.settings.temperature if temperature is None else temperature
            ),
            "max_tokens": max_tokens or self.settings.max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if json_mode:
            # DeepSeek 兼容 OpenAI 的 json_object，失败时上层还有宽松解析兜底
            kwargs["response_format"] = {"type": "json_object"}

        last_err: Exception | None = None
        t0 = time.time()
        for attempt in range(3):
            try:
                resp = self.client.chat.completions.create(**kwargs)
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        else:
            raise RuntimeError(f"LLM 调用失败（已重试 2 次）：{last_err}") from last_err

        latency = time.time() - t0
        msg = resp.choices[0].message
        usage = resp.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        cost = (
            prompt_tokens / 1_000_000 * self.settings.price_in
            + completion_tokens / 1_000_000 * self.settings.price_out
        )

        return ChatResult(
            content=msg.content or "",
            tool_calls=list(msg.tool_calls or []),
            model=resp.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_s=round(latency, 2),
            cost_yuan=round(cost, 5),
            raw_message={
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in (msg.tool_calls or [])
                ],
            },
        )
