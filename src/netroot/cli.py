"""命令行入口：一条命令完成"描述症状 → 追问 → 诊断 → 报障话术"。

用法：
    python run.py "家里移动100兆，晚上看视频一直转圈，所有设备都这样，测速只有30兆"
    python run.py --demo E02            # 跑评测集里的第 2 条
    python run.py --demo E02 --auto     # 自动选第一个选项，用于快速冒烟
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import BroadbandAgent
from .config import ROOT, get_settings
from .console import enable_utf8_console
from .llm import LLMClient
from .retrieval import build_retriever
from .schemas import DiagnosisReport, Slots
from .trace import log_run


def load_eval_case(case_id: str) -> dict:
    path = ROOT / "data" / "eval_set.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["case_id"].lower() == case_id.lower():
            return row
    raise SystemExit(f"评测集里没有 {case_id}")


def ask_questions(questions, auto: bool) -> dict[str, str]:
    answers: dict[str, str] = {}
    for q in questions:
        print(f"\n❓ {q.question}")
        for i, opt in enumerate(q.options, 1):
            print(f"   {i}. {opt}")
        if auto:
            choice = q.options[0]
            print(f"   （自动选择）{choice}")
        else:
            raw = input("   请输入序号或直接打字：").strip()
            if raw.isdigit() and 1 <= int(raw) <= len(q.options):
                choice = q.options[int(raw) - 1]
            else:
                choice = raw or q.options[-1]
        if "打字" in choice:
            choice = input("   请输入具体结果：").strip() or "未提供"
        answers[q.slot] = choice
    return answers


def fill_slots(slots: Slots, answers: dict[str, str]) -> Slots:
    data = slots.model_dump()
    for slot, value in answers.items():
        data[slot] = value
    return Slots(**data)


def main(argv: list[str] | None = None) -> int:
    enable_utf8_console()
    parser = argparse.ArgumentParser(description="宽带医生：家庭宽带自助诊断")
    parser.add_argument("text", nargs="*", help="用户描述")
    parser.add_argument("--demo", help="跑评测集里的某条，如 E02")
    parser.add_argument("--auto", action="store_true", help="自动回答追问（冒烟用）")
    parser.add_argument("--no-followup", action="store_true", help="报告后不进入追问")
    parser.add_argument("--quiet", action="store_true", help="不打印工具调用明细")
    args = parser.parse_args(argv)

    if args.demo:
        row = load_eval_case(args.demo)
        text = row["user_text"]
        print(f"[评测样本 {row['case_id']}] {text}")
        print(f"[标注] 类别={row['gold_category']} 处置={row['gold_disposition']}")
    else:
        text = " ".join(args.text).strip()
        if not text:
            parser.print_help()
            return 2

    settings = get_settings()
    client = LLMClient(settings)
    retriever = build_retriever(ROOT / "data" / "knowledge")
    agent = BroadbandAgent(client, retriever, settings)

    slots = Slots()
    asked: set[str] = set()
    history: list[dict] = []
    origin = text
    result = None

    for round_no in range(settings.max_rounds):
        result = agent.step(text, slots, history, round_no, asked)
        if result.status != "ask":
            break
        answers = ask_questions(result.questions, args.auto)
        asked.update(answers)
        slots = fill_slots(result.slots, answers)
        history.append({"user": text, "answers": answers})
        text = origin + "；补充：" + "；".join(f"{k}={v}" for k, v in answers.items())

    if result is None or result.report is None:
        print("没有形成诊断结果。")
        return 1

    print("\n" + "=" * 60)
    print(result.report.to_markdown())
    print("=" * 60)

    if result.meta and not args.quiet:
        tools = [t["name"] for t in result.meta.get("tools", [])]
        print(
            f"\n[运行信息] 工具调用 {tools}｜步数 {result.meta.get('steps')}｜"
            f"tokens {result.meta.get('prompt_tokens')}+{result.meta.get('completion_tokens')}｜"
            f"成本 ¥{result.meta.get('cost_yuan')}｜耗时 {result.meta.get('latency_s')}s"
        )

    log_run(
        {
            "case": args.demo or "adhoc",
            "user_text": origin,
            "slots": result.slots.model_dump(),
            "report": result.report.model_dump(),
            "meta": result.meta,
        }
    )

    if not args.no_followup and sys.stdin.isatty():
        while True:
            try:
                q = input("\n继续追问（直接回车退出）：").strip()
            except EOFError:
                break
            if not q:
                break
            print("\n" + agent.answer_followup(q, result.report, history))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
