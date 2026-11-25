"""四个确定性工具：知识检索、指示灯查表、带宽估算、报障话术。

设计原则：凡是"查表能查、算数能算、模板能填"的，都不交给模型自由发挥。
模型只负责理解口语、做归因、组织语言。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"

_DEVICES = json.loads((DATA / "devices.json").read_text(encoding="utf-8"))
_PLANS = json.loads((DATA / "plans.json").read_text(encoding="utf-8"))

TOOL_SPECS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": (
                "检索宽带故障知识库，返回手册原文片段。需要确认故障原因、排查步骤、"
                "报修依据时必须调用，不要凭记忆回答。可限定 F1-F9 某一篇。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索关键词，用用户的现象描述"},
                    "doc_id": {
                        "type": "string",
                        "description": "可选，限定文档：F1 光猫/F2 路由器/F3 WiFi/F4 账号/F5 运营商/F6 终端/F7 网线/F8 套餐/F9 分诊",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_led",
            "description": (
                "查询光猫或路由器某个指示灯的含义。用户描述了灯的颜色/状态时调用，"
                "不要自己编造颜色含义。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "device_type": {"type": "string", "enum": ["光猫", "路由器"]},
                    "led": {"type": "string", "description": "灯的名称，如 光信号、LOS、PON、Internet"},
                    "state": {"type": "string", "description": "状态，如 红灯常亮、红色闪烁、不亮、常亮"},
                },
                "required": ["device_type", "led", "state"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "estimate_bandwidth",
            "description": (
                "估算家庭实际需要多少带宽，并判断当前套餐够不够。用户提到卡顿、多人使用、"
                "4K 视频、网课、游戏、测速不达标时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "activities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "主要用途，如 4K视频、网课、在线游戏、视频会议、云盘下载",
                    },
                    "devices": {"type": "integer", "description": "同时上网的设备数"},
                    "plan": {"type": "string", "description": "当前套餐，如 100M、300M、500M、1000M"},
                },
                "required": ["activities"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_isp_ticket",
            "description": (
                "生成可直接复制给运营商客服的报障话术。当判断需要运营商上门处理时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symptom": {"type": "string", "description": "故障现象，一句话"},
                    "checks_done": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "用户已经做过的排查",
                    },
                    "plan": {"type": "string", "description": "宽带套餐，如 移动 100M"},
                    "contact_window": {"type": "string", "description": "方便上门的时间"},
                },
                "required": ["symptom"],
            },
        },
    },
]


def _norm_state(state: str) -> str:
    s = state.strip()
    if "红" in s and "闪" in s:
        return "红色闪烁"
    if "红" in s:
        return "红色"
    if "不亮" in s or "灭" in s or "没亮" in s:
        return "不亮"
    if "绿" in s:
        return "常亮绿色"
    if "闪" in s:
        return "闪烁"
    if "常亮" in s or "亮" in s:
        return "常亮"
    return s


def lookup_led(device_type: str, led: str, state: str) -> dict:
    table = _DEVICES["generic"].get(device_type, {})
    norm = _norm_state(state)
    entry = table.get(led)
    if entry is None:
        # 模糊匹配灯名，如用户说"光信号灯"、表里是"光信号"
        for key in table:
            if key in led or led in key:
                entry = table[key]
                led = key
                break
    if entry is None:
        return {"found": False, "message": f"知识库未收录 {device_type} 的「{led}」指示灯"}
    if norm in entry:
        meaning = entry[norm]
    else:
        meaning = next(iter(entry.values()))
    return {"found": True, "device_type": device_type, "led": led, "state": norm, "meaning": meaning}


def _match_activity(act: str, table: list[dict]) -> dict | None:
    """把用户说法匹配到用途表。先整体匹配，再按词匹配，避免"4K视频"被"1080p 视频"抢走。"""
    act_norm = act.replace(" ", "").lower()
    best, best_score = None, 0
    for item in table:
        name = item["name"]
        name_norm = name.replace(" ", "").lower()
        if act_norm == name_norm:
            return item
        score = 0
        if act_norm in name_norm or name_norm in act_norm:
            score = 100
        else:
            for part in re.split(r"[/、\s]+", name):
                if part and part.lower() in act_norm:
                    score = max(score, len(part))
        if score > best_score:
            best, best_score = item, score
    return best


def estimate_bandwidth(activities: list[str], devices: int = 1, plan: str | None = None) -> dict:
    table = _PLANS["activities"]
    per_device = _PLANS["device_overhead_mbps"]
    required = 0.0
    matched: list[dict] = []
    unmatched: list[str] = []
    for act in activities or []:
        hit = _match_activity(act, table)
        if hit:
            required += hit["mbps_per_stream"]
            matched.append({"activity": hit["name"], "mbps": hit["mbps_per_stream"]})
        else:
            unmatched.append(act)
    required += max(devices, 1) * per_device

    result: dict = {
        "required_mbps": round(required, 1),
        "matched": matched,
        "unmatched": unmatched,
        "devices": devices,
    }

    if plan:
        plan_mbps = None
        for p in _PLANS["plans"]:
            if p["name"].lower() in plan.lower() or plan.lower() in p["name"].lower():
                plan_mbps = p["down_mbps"]
                break
        if plan_mbps:
            ratio = required / plan_mbps
            verdict = "够用" if ratio <= 0.6 else ("偏紧" if ratio <= 0.9 else "不够")
            recommend = plan
            if verdict == "不够":
                for p in _PLANS["plans"]:
                    if p["down_mbps"] > plan_mbps and p["down_mbps"] >= required / 0.6:
                        recommend = p["name"]
                        break
            result.update(
                {
                    "plan_mbps": plan_mbps,
                    "ratio": round(ratio, 2),
                    "verdict": verdict,
                    "recommend_plan": recommend,
                    "note": "带宽需求为经验估算，实际还受 WiFi、网口、服务器端影响",
                }
            )
    return result


def build_isp_ticket(
    symptom: str,
    checks_done: list[str] | None = None,
    plan: str | None = None,
    contact_window: str | None = None,
) -> dict:
    checks = checks_done or ["已重启光猫和路由器"]
    lines = ["【宽带报障】", f"故障现象：{symptom}"]
    if plan:
        lines.append(f"宽带信息：{plan}")
    lines.append("已排查：")
    lines.extend(f"{i}. {c}" for i, c in enumerate(checks, 1))
    lines.append("诉求：请安排师傅上门检测线路与设备，并告知预计上门时间。")
    if contact_window:
        lines.append(f"方便上门时间：{contact_window}")
    else:
        lines.append("方便上门时间：工作日晚间或周末全天")
    return {"ticket": "\n".join(lines)}


class ToolBox:
    """工具调度器：统一执行、记录调用轨迹、供引用校验使用。"""

    def __init__(self, retriever):
        self.retriever = retriever

    def dispatch(self, name: str, args: dict) -> dict:
        if name == "search_knowledge":
            results, meta = self.retriever.search(
                query=args.get("query", ""),
                top_k=5,
                doc_id=args.get("doc_id") or None,
            )
            return {
                "results": [
                    {
                        "chunk_id": r["chunk_id"],
                        "doc_id": r["doc_id"],
                        "section": r["section"],
                        "text": r["text"][:800],
                        "score": r["score"],
                    }
                    for r in results
                ],
                "unknown_doc": meta.get("unknown_doc", False),
            }
        if name == "lookup_led":
            return lookup_led(
                args.get("device_type", "光猫"),
                args.get("led", "光信号"),
                args.get("state", ""),
            )
        if name == "estimate_bandwidth":
            return estimate_bandwidth(
                args.get("activities", []),
                int(args.get("devices", 1) or 1),
                args.get("plan"),
            )
        if name == "build_isp_ticket":
            return build_isp_ticket(
                args.get("symptom", ""),
                args.get("checks_done"),
                args.get("plan"),
                args.get("contact_window"),
            )
        return {"error": f"未知工具 {name}"}
