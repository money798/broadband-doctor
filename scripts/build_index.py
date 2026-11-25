"""构建检索索引并做冒烟测试（宽带医生版）。

用法：
    .\\.venv\\Scripts\\python.exe scripts\\build_index.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from netroot.console import enable_utf8_console  # noqa: E402
from netroot.retrieval import build_retriever  # noqa: E402


def main() -> int:
    enable_utf8_console()
    retriever = build_retriever(ROOT / "data" / "knowledge")
    chunks = retriever.chunks
    docs = retriever.doc_ids

    print(f"知识库：{len(docs)} 篇文档，{len(chunks)} 个 chunk")
    print("文档：" + "、".join(docs))

    out_dir = ROOT / "data" / "index"
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "chunks.json").open("w", encoding="utf-8") as f:
        json.dump([c.__dict__ for c in chunks], f, ensure_ascii=False, indent=2)
    print(f"chunk 清单已写入 {out_dir / 'chunks.json'}")

    queries = [
        "光猫光信号灯红了，上不了网",
        "卧室关门就没信号",
        "千兆宽带测速只有 95 兆",
        "晚上看视频一直转圈",
    ]
    print("\n--- 冒烟测试 ---")
    for q in queries:
        results, meta = retriever.search(q, top_k=3)
        print(f"\nQ: {q}")
        for r in results:
            print(f"   [{r['chunk_id']}] {r['section']}  score={r['score']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
