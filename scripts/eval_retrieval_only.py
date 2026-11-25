"""只测检索：在 30 条评测集上算 Recall@5 / Hit@1（不进 LLM）。

用法：
    .\\.venv\\Scripts\\python.exe scripts\\eval_retrieval_only.py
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
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "eval_set.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # 拒答类没有"正确文档"，不参与检索召回统计
    usable = [r for r in rows if not r["expect_refusal"]]

    hit1 = recall5 = 0
    misses: list[str] = []
    for row in usable:
        gold_doc = row["gold_evidence_hint"][0]
        results, _ = retriever.search(row["user_text"], top_k=5)
        docs = [r["doc_id"] for r in results]
        if gold_doc in docs:
            recall5 += 1
        if docs and docs[0] == gold_doc:
            hit1 += 1
        else:
            misses.append(
                f"{row['case_id']}: 期望 {gold_doc}，实际 {docs[:3]} | {row['user_text'][:30]}"
            )

    n = len(usable)
    print(f"可用样本：{n} 条（跳过 {len(rows) - n} 条拒答类）")
    print(f"Recall@5 = {recall5}/{n} = {recall5 / n:.1%}")
    print(f"Hit@1    = {hit1}/{n} = {hit1 / n:.1%}")
    if misses:
        print("\n未命中：")
        for m in misses:
            print("  " + m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
