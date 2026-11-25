"""基线 A：把用户原话直接丢给 LLM，不检索、不追问、不给工具。

目的：证明"Agent 比裸模型强"，而不是只跟自己比。
用法：
    python eval/baseline_gpt_only.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from netroot.agent import parse_json_loose  # noqa: E402
from netroot.config import get_settings  # noqa: E402
from netroot.console import enable_utf8_console  # noqa: E402
from netroot.llm import LLMClient  # noqa: E402

LEGEND = """F1 光猫/入户光缆（红灯、LOS、光衰）
F2 路由器故障/老化/过热
F3 WiFi 覆盖/干扰/频段/信道
F4 宽带账号/欠费/拨号 691
F5 运营商侧故障/区域断网/DNS/晚高峰拥塞
F6 终端设备问题（单台设备、DNS 设置、VPN）
F7 网线/网口/百兆瓶颈
F8 套餐与测速预期（单位、WiFi 损耗、带宽不足）
F9 通用分诊、无法归类"""

SYSTEM = f"""你是宽带装维工程师。根据用户一句话判断故障属于哪一类：

{LEGEND}

只输出 JSON：{{"category": "F1-F9 之一"}}，不要解释。"""


def main() -> int:
    enable_utf8_console()
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "eval_set.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    normal = [r for r in rows if r["gold_category"] not in {"SAFETY", "INSUFFICIENT"}]
    client = LLMClient(get_settings())

    hits = 0
    details = []
    for row in normal:
        res = client.chat(
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": row["user_text"]},
            ],
            temperature=0,
            max_tokens=60,
            json_mode=True,
        )
        try:
            pred = parse_json_loose(res.content).get("category", "?")
        except Exception:  # noqa: BLE001
            pred = "?"
        ok = pred == row["gold_category"]
        hits += ok
        details.append({"case_id": row["case_id"], "gold": row["gold_category"], "pred": pred, "ok": ok})
        print(f"{row['case_id']} gold={row['gold_category']} pred={pred} {'OK' if ok else 'MISS'}")

    acc = hits / len(normal)
    print(f"\n裸模型基线 Hit@1 = {hits}/{len(normal)} = {acc:.1%}")
    out = ROOT / "eval"
    (out / "baseline_gpt_only.json").write_text(
        json.dumps({"accuracy": acc, "details": details}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
