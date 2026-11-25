"""运行轨迹落盘：每次诊断记一行 JSONL，评测和面试数据都从这里来。"""

from __future__ import annotations

import json
import time
from pathlib import Path

TRACE_DIR = Path(__file__).resolve().parents[2] / "traces"


def log_run(record: dict) -> Path:
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    path = TRACE_DIR / "runs.jsonl"
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **record}
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return path
