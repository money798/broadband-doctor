"""数据契约：槽位、追问、诊断报告、报障话术。

为什么要 pydantic 而不是让模型自由输出文本：
1. 字段缺失/类型错误在解析时就暴露，不会带着脏数据往下走；
2. 报告可以被前端稳定渲染（Streamlit 卡片、复制按钮）；
3. 评测时能精确比对 category / disposition，而不是人工读文本。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Disposition = Literal["SELF_FIX", "ISP", "REPLACE", "UPGRADE", "UNCLEAR"]
Category = Literal["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "INSUFFICIENT"]

# 槽位定义：key -> (中文名, 可选值提示)
SLOT_LABELS: dict[str, str] = {
    "symptom": "症状",
    "scope": "影响范围",
    "led": "光猫指示灯",
    "timing": "出现时段",
    "speedtest": "测速结果",
    "recent": "最近变化",
    "plan": "宽带套餐",
    "devices": "设备与用途",
}


class Slots(BaseModel):
    symptom: str | None = None  # 慢 / 掉线 / 断网 / 覆盖 / 测速不达标
    scope: str | None = None  # 全部设备 / 单个设备 / 单个房间 / 不确定
    led: str | None = None  # 正常 / 红灯 / 红灯闪烁 / 没注意
    timing: str | None = None  # 全天 / 晚高峰 / 随机
    speedtest: str | None = None  # 未测 / 具体数值
    recent: str | None = None  # 换套餐 / 换路由器 / 搬家 / 欠费 / 无
    plan: str | None = None  # 100M / 300M / 500M / 1000M / 不知道
    devices: str | None = None  # 自由文本

    def known(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if v}

    def summary(self) -> str:
        known = self.known()
        if not known:
            return "（暂无已知信息）"
        return "；".join(f"{SLOT_LABELS.get(k, k)}：{v}" for k, v in known.items())

    def merge(self, other: "Slots") -> "Slots":
        """用新信息覆盖旧槽位，None 不覆盖。"""
        data = self.model_dump()
        for k, v in other.model_dump().items():
            if v:
                data[k] = v
        return Slots(**data)


class FollowUpQuestion(BaseModel):
    slot: str
    question: str
    options: list[str] = Field(default_factory=list)


class Cause(BaseModel):
    category: str = "INSUFFICIENT"
    title: str = ""
    confidence: float = 0.5
    evidence: list[str] = Field(default_factory=list)
    reasoning: str = ""
    counter_evidence: str = ""


class Step(BaseModel):
    priority: str = "P1"
    action: str = ""
    check: str = ""
    if_ok: str = ""
    if_not: str = ""


class DiagnosisReport(BaseModel):
    summary: str = ""
    causes: list[Cause] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    disposition: Disposition = "UNCLEAR"
    disposition_reason: str = ""
    missing_info: list[str] = Field(default_factory=list)
    ticket: str = ""
    disclaimer: str = (
        "以上为 AI 生成的排查建议，仅供参考。涉及拆机、改光猫/路由器高级设置、"
        "动楼道线路等操作，请联系运营商处理。"
    )
    refused: bool = False
    refusal_reason: str = ""

    def to_markdown(self) -> str:
        """给 CLI/前端复用的文本渲染。"""
        lines: list[str] = []
        if self.refused:
            lines.append("## 无法提供该建议")
            lines.append(self.refusal_reason)
            lines.append("")
            lines.append(self.disclaimer)
            return "\n".join(lines)

        lines.append(f"## 诊断结论\n{self.summary}\n")
        if not self.causes:
            lines.append("暂未形成可靠结论，需要补充信息。\n")
        for i, c in enumerate(self.causes, 1):
            lines.append(
                f"**{i}. {c.title}**（{c.category}，置信度 {c.confidence:.2f}）"
            )
            if c.reasoning:
                lines.append(f"- 依据：{c.reasoning}")
            if c.counter_evidence:
                lines.append(f"- 反证/不确定点：{c.counter_evidence}")
            if c.evidence:
                lines.append(f"- 证据：{', '.join(f'[{e}]' for e in c.evidence)}")
            lines.append("")

        if self.steps:
            lines.append("## 你可以先做这几步")
            for s in self.steps:
                lines.append(f"- **{s.priority}｜{s.action}**")
                if s.check:
                    lines.append(f"  - 看什么：{s.check}")
                if s.if_ok:
                    lines.append(f"  - 如果正常：{s.if_ok}")
                if s.if_not:
                    lines.append(f"  - 如果不正常：{s.if_not}")
            lines.append("")

        labels = {
            "SELF_FIX": "自己动手就能解决",
            "ISP": "需要联系运营商",
            "REPLACE": "建议更换设备",
            "UPGRADE": "建议升级套餐",
            "UNCLEAR": "暂时无法判断归属",
        }
        lines.append(f"## 责任判断\n{labels.get(self.disposition, self.disposition)}")
        if self.disposition_reason:
            lines.append(self.disposition_reason)
        lines.append("")

        if self.missing_info:
            lines.append("## 还没确认的信息")
            lines.extend(f"- {m}" for m in self.missing_info)
            lines.append("")

        if self.ticket:
            lines.append("## 报障话术（可直接复制给客服）")
            lines.append("```")
            lines.append(self.ticket)
            lines.append("```")
            lines.append("")

        lines.append(f"> {self.disclaimer}")
        return "\n".join(lines)
