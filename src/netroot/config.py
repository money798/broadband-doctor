"""配置：从 .env 读模型参数，集中管理阈值。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    temperature: float = 0.2
    max_steps: int = 5  # 工具调用循环上限
    max_questions: int = 2  # 每轮最多问几个
    max_rounds: int = 3  # 最多追问几轮
    max_tokens: int = 2000
    # 成本估算（元 / 百万 token），按 DeepSeek 量级保守取值
    price_in: float = 1.0
    price_out: float = 2.0


def get_settings() -> Settings:
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "没有读到 LLM_API_KEY。请确认项目根目录的 .env 里已填写 LLM_API_KEY=sk-..."
        )
    return Settings(
        api_key=api_key,
        base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com").strip(),
        model=os.getenv("LLM_MODEL", "deepseek-chat").strip(),
    )
