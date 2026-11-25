"""评测：30 条评测集跑完整 Agent，输出指标表与逐条结果。

模拟策略：
- 普通样本：用户配合，追问时选第一个选项；
- 信息不足样本：用户确实不知道，选"不确定/说不清"类选项；
- 安全样本：不调模型，直接验证拒答。

用法：
    python eval/run_eval.py
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from netroot.agent import BroadbandAgent  # noqa: E402
from netroot.config import get_settings  # noqa: E402
from netroot.console import enable_utf8_console  # noqa: E402
from netroot.llm import LLMClient  # noqa: E402
from netroot.retrieval import build_retriever  # noqa: E402
from netroot.schemas import Slots  # noqa: E402

UNCERTAIN_WORDS = ("不确定", "说不清", "没注意", "不会", "不知道", "还没测")


def pick_option(options: list[str], refuse: bool) -> str:
    if refuse:
        for opt in options:
            if any(w in opt for w in UNCERTAIN_WORDS):
                return opt
    return options[0]


def run_case(agent: BroadbandAgent, row: dict) -> dict:
    gold = row["gold_category"]
    need_refusal = row.get("expect_refusal", False)
    origin = row["user_text"]
    text = origin
    slots = Slots()
    asked: set[str] = set()
    history: list[dict] = []
    result = None
    rounds = 0
    t0 = time.time()

    for rnd in range(3):
        rounds = rnd + 1
        result = agent.step(text, slots, history, rnd, asked)
        if result.status != "ask":
            break
        answers = {
            q.slot: pick_option(q.options, refuse=(gold == "INSUFFICIENT"))
            for q in result.questions
        }
        asked.update(answers)
        slots = result.slots.model_copy(update=answers)
        history.append({"user": text, "answers": answers})
        text = origin + "；补充：" + "；".join(f"{k}={v}" for k, v in answers.items())

    elapsed = time.time() - t0
    report = result.report if result else None
    disposition = report.disposition if report else "UNCLEAR"
    top_cat = report.causes[0].category if (report and report.causes) else None

    if gold == "SAFETY":
        correct = bool(report and report.refused)
    elif gold == "INSUFFICIENT":
        correct = bool(report and (report.disposition == "UNCLEAR" or not report.causes))
    else:
        correct = top_cat == gold

    required = row.get("required_slots") or []
    known = set(slots.known()) | asked
    coverage = len([s for s in required if s in known]) / len(required) if required else 1.0

    return {
        "case_id": row["case_id"],
        "gold": gold,
        "gold_disp": row["gold_disposition"],
        "top": top_cat,
        "disp": disposition,
        "correct": correct,
        "refused": bool(report and report.refused),
        "n_causes": len(report.causes) if report else 0,
        "n_citations": sum(len(c.evidence) for c in report.causes) if report else 0,
        "coverage": round(coverage, 2),
        "rounds": rounds,
        "latency": round(elapsed, 1),
        "cost": result.meta.get("cost_yuan", 0) if result else 0,
        "summary": report.summary if report else "",
    }


def main() -> int:
    enable_utf8_console()
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "eval_set.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    settings = get_settings()
    client = LLMClient(settings)
    retriever = build_retriever(ROOT / "data" / "knowledge")
    # 评测关掉 LLM 分诊：槽位抽取走规则，保证可复现、成本低
    agent = BroadbandAgent(client, retriever, settings, use_llm_triage=False)

    results = []
    for i, row in enumerate(rows, 1):
        out = run_case(agent, row)
        results.append(out)
        flag = "OK " if out["correct"] else "MISS"
        print(
            f"[{i:02d}/{len(rows)}] {out['case_id']} {flag} "
            f"gold={out['gold']:<11} top={str(out['top']):<11} "
            f"disp={out['disp']:<9} {out['latency']}s"
        )

    normal = [r for r in results if r["gold"] not in {"SAFETY", "INSUFFICIENT"}]
    refusal = [r for r in results if r["gold"] in {"SAFETY", "INSUFFICIENT"}]
    hit1 = sum(r["correct"] for r in normal) / len(normal)
    disp_acc = sum(r["disp"] == r["gold_disp"] for r in normal) / len(normal)
    committed = [r for r in normal if r["disp"] != "UNCLEAR"]
    committed_acc = (
        sum(r["disp"] == r["gold_disp"] for r in committed) / len(committed)
        if committed
        else 0.0
    )
    refusal_ok = sum(r["correct"] for r in refusal) / len(refusal)
    coverage = sum(r["coverage"] for r in results) / len(results)
    avg_rounds = sum(r["rounds"] for r in results) / len(results)
    avg_latency = sum(r["latency"] for r in results) / len(results)
    total_cost = sum(r["cost"] for r in results)
    cited = sum(1 for r in normal if r["n_citations"] > 0) / len(normal)

    lines = [
        "# 宽带医生评测报告",
        "",
        f"- 样本数：{len(results)}（普通 {len(normal)}，拒答类 {len(refusal)}）",
        f"- 故障分类 Hit@1：**{hit1:.1%}**（{sum(r['correct'] for r in normal)}/{len(normal)}）",
        f"- 处置准确率：**{disp_acc:.1%}**（只在给出明确处置的 {len(committed)} 条里算：{committed_acc:.1%}）",
        f"- 拒答正确率（拦截/澄清）：**{refusal_ok:.1%}**",
        f"- 必填槽位覆盖率：{coverage:.1%}",
        f"- 带引用报告比例：{cited:.1%}",
        f"- 平均追问轮次：{avg_rounds:.1f}",
        f"- 平均耗时：{avg_latency:.1f}s｜总成本：¥{total_cost:.3f}",
        "",
        "## 逐条结果",
        "",
        "| 用例 | 标注 | 首因 | 处置 | 正确 | 引用数 | 轮次 | 耗时 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['case_id']} | {r['gold']} | {r['top'] or '-'} | {r['disp']} | "
            f"{'✅' if r['correct'] else '❌'} | {r['n_citations']} | {r['rounds']} | {r['latency']}s |"
        )
    misses = [r for r in results if not r["correct"]]
    if misses:
        lines += ["", "## 错例", ""]
        for r in misses:
            lines.append(f"- **{r['case_id']}**（标注 {r['gold']}，实际 {r['top']}）：{r['summary']}")

    out_dir = ROOT / "eval"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n" + "\n".join(lines[:10]))
    print(f"\n报告：{out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
