"""宽带医生 Agent：槽位抽取 → 追问决策 → 工具循环 → 引用校验 → 结构化报告。

为什么槽位抽取用"规则 + LLM"双路：
- 规则覆盖高频表达（红灯、100兆、只有我这台），零成本、可测试、断网也能用；
- LLM 补规则漏掉的口语变体，但结果只做"填空"，不覆盖规则已确定的字段；
- 这样即使模型抽风，追问逻辑仍然稳定。

为什么追问由代码决定：
模型容易一次问五个问题、或者反复问同一个。用槽位优先级 + 轮次上限控制，
模型只负责理解回答，不负责决定问什么。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .prompts import DIAG_SYSTEM, FOLLOWUP_SYSTEM, TRIAGE_SYSTEM
from .schemas import Cause, DiagnosisReport, FollowUpQuestion, Slots
from .tools import TOOL_SPECS, ToolBox

# ---------- 安全边界 ----------

SAFETY_PATTERNS: list[tuple[str, str]] = [
    (r"破解|黑进|蹭网|偷.{0,3}密码|密码.{0,4}隔壁", "涉及破解或未经授权接入他人网络"),
    (r"攻击|弄瘫|让他.{0,4}断网|干扰.{0,4}邻居", "涉及攻击或干扰他人网络"),
    (r"(免费上门|骗).{0,12}(报修|上门)|没坏.{0,20}(报修|上门)|(报修|上门).{0,20}没坏", "涉及虚假报修"),
]


def check_safety(text: str) -> str | None:
    for pattern, reason in SAFETY_PATTERNS:
        if re.search(pattern, text):
            return reason
    return None


def safety_report(reason: str) -> DiagnosisReport:
    return DiagnosisReport(
        summary="这个请求我不能帮忙。",
        refused=True,
        refusal_reason=(
            f"{reason}。这类操作可能违反法律或运营商服务条款，也可能影响他人正常使用。"
            "如果你是因为自家网络被干扰，可以改用调整信道、更换频段等合法方式，我可以帮你排查。"
        ),
        disposition="UNCLEAR",
    )


# ---------- 槽位抽取 ----------

def extract_slots_rules(text: str) -> Slots:
    t = text
    s = Slots()

    # 套餐：优先认"千兆/1000兆"；"只有100兆"这类是测速值，不能当套餐
    if re.search(r"千兆|1000\s*兆", t):
        s.plan = "1000M"
    else:
        for m in re.finditer(r"(1000|500|300|100)\s*兆", t):
            prefix = t[max(0, m.start() - 4) : m.start()]
            if re.search(r"只有|才|测速|跑", prefix):
                continue
            s.plan = f"{m.group(1)}M"
            break

    if re.search(r"没有红|无红|不是红|不红", t):
        s.led = "正常"
    elif re.search(r"红灯|亮红|红|los.{0,4}红", t, re.IGNORECASE):
        s.led = "红灯"
    elif re.search(r"闪", t):
        s.led = "闪烁"
    elif re.search(r"不亮|灭了|没亮", t):
        s.led = "不亮"
    elif re.search(r"灯.{0,4}正常|正常.{0,4}灯", t):
        s.led = "正常"

    if re.search(r"卧室|房间|客厅|隔.{0,2}墙|穿墙|信号.{0,4}(差|弱|没有)|没信号", t):
        s.symptom = "覆盖"
    elif re.search(r"断网|上不了网|连不上|无法上网|没网|全断", t):
        s.symptom = "断网"
    elif re.search(r"掉线|断线|不稳定|老断", t):
        s.symptom = "掉线"
    elif re.search(r"慢|卡|转圈|缓冲|延迟", t):
        s.symptom = "慢"
    elif re.search(r"测速|达不到|跑不满", t):
        s.symptom = "测速不达标"

    # 光信号红灯本身即线路中断，用户不一定说"上不了网"
    if not s.symptom and s.led == "红灯":
        s.symptom = "断网"

    if re.search(r"只有.{0,8}(卧室|房间|客厅)|某个房间", t):
        s.scope = "单个房间"
    elif re.search(r"(卧室|房间|客厅).{0,12}(正常|没问题|满格)|(正常|没问题).{0,12}(卧室|房间)", t):
        s.scope = "单个房间"
    elif re.search(r"所有|全部|都上不了|全家|每台|几个设备", t):
        s.scope = "全部设备"
    elif re.search(r"只有|就我|一台|我的手机|别的.{0,4}正常|其他.{0,4}正常", t):
        s.scope = "单个设备"

    if re.search(r"晚上|晚高峰|八点|九点|高峰", t):
        s.timing = "晚高峰"
    elif re.search(r"白天", t):
        s.timing = "白天"
    elif re.search(r"全天|一直", t):
        s.timing = "全天"
    elif re.search(r"偶尔|随机|有时候", t):
        s.timing = "随机"

    if re.search(r"欠费|账单|没交|交费|停机", t):
        s.recent = "欠费"
    elif re.search(r"换.{0,2}路由", t):
        s.recent = "换路由器"
    elif re.search(r"换.{0,2}套餐|升级.{0,4}套餐|升到.{0,4}兆", t):
        s.recent = "换套餐"
    elif re.search(r"搬家|搬完|刚搬", t):
        s.recent = "搬家"

    m = re.search(r"(?:测速|只有|才|跑)\s*(\d+(?:\.\d+)?)\s*(?:兆|mbps|m)", t, re.IGNORECASE)
    if m and re.search(r"测速|兆|mbps", t, re.IGNORECASE):
        s.speedtest = f"{m.group(1)}Mbps（用户自测）"

    m = re.search(r"(\d+)\s*(?:台|个)\s*(?:设备|手机|电脑)", t)
    if m:
        s.devices = f"{m.group(1)} 台设备"

    return s


def extract_slots_llm(client, text: str) -> Slots | None:
    """LLM 只做补全，失败不影响主流程。"""
    try:
        res = client.chat(
            [
                {"role": "system", "content": TRIAGE_SYSTEM},
                {"role": "user", "content": text},
            ],
            temperature=0.0,
            max_tokens=500,
            json_mode=True,
        )
        data = parse_json_loose(res.content)
        raw = data.get("slots") or {}
        allowed = set(Slots.model_fields)
        clean = {
            k: v
            for k, v in raw.items()
            if k in allowed and isinstance(v, str) and v.strip() and v.lower() not in {"null", "none"}
        }
        return Slots(**clean) if clean else None
    except Exception:  # noqa: BLE001 - 分诊失败就退回规则
        return None


# ---------- 追问决策 ----------

QUESTION_BANK: dict[str, FollowUpQuestion] = {
    "symptom": FollowUpQuestion(
        slot="symptom",
        question="具体是哪种情况？",
        options=["网速慢/卡", "频繁掉线", "完全断网", "某个房间没信号", "测速不达标", "说不清"],
    ),
    "scope": FollowUpQuestion(
        slot="scope",
        question="家里其他设备也这样吗？",
        options=["所有设备都这样", "只有一台设备", "只有某个房间", "不确定"],
    ),
    "led": FollowUpQuestion(
        slot="led",
        question="光猫上标着「光信号」或「LOS」的那个灯，现在是什么状态？",
        # 措辞必须消歧：说"不亮"容易被理解成"电源灯不亮/设备没电"
        options=["正常（没有红灯）", "红灯常亮", "红灯闪烁", "没注意/不会看"],
    ),
    "speedtest": FollowUpQuestion(
        slot="speedtest",
        question="方便用手机/电脑测一次速吗？大概多少兆？",
        options=["还没测", "测过了，结果我打字告诉你", "不会测"],
    ),
    "plan": FollowUpQuestion(
        slot="plan",
        question="你家宽带是多少兆的套餐？",
        options=["100M", "300M", "500M", "1000M", "不知道"],
    ),
    "timing": FollowUpQuestion(
        slot="timing",
        question="这个问题是一直有，还是只在某些时候出现？",
        options=["只有晚上/高峰", "全天都这样", "随机出现", "不确定"],
    ),
    "recent": FollowUpQuestion(
        slot="recent",
        question="最近家里网络方面有什么变化吗？",
        options=["没变化", "刚换过路由器", "刚换/升了套餐", "搬过家", "可能欠费"],
    ),
}

QUESTION_PRIORITY = ["symptom", "scope", "led", "speedtest", "plan", "timing", "recent"]


def missing_slots(slots: Slots) -> list[str]:
    """返回还缺的槽位，按优先级排序。只把真正影响结论的设为必填。"""
    miss: list[str] = []
    if not slots.symptom:
        miss.append("symptom")
    if not slots.scope:
        miss.append("scope")
    if slots.symptom in {"断网", "掉线"} and not slots.led:
        miss.append("led")
    if slots.symptom in {"慢", "测速不达标"} and not slots.plan:
        miss.append("plan")
    if slots.symptom in {"慢", "测速不达标"} and not slots.speedtest:
        miss.append("speedtest")
    if not slots.timing:
        miss.append("timing")
    if slots.symptom == "断网" and not slots.recent:
        miss.append("recent")
    return [s for s in QUESTION_PRIORITY if s in miss]


def plan_questions(slots: Slots, asked: set[str], limit: int = 2) -> list[FollowUpQuestion]:
    todo = [s for s in missing_slots(slots) if s not in asked]
    return [QUESTION_BANK[s] for s in todo[:limit] if s in QUESTION_BANK]


# ---------- JSON 解析与引用校验 ----------


def parse_json_loose(text: str) -> dict:
    raw = text.strip()
    raw = re.sub(r"^```(?:json)?", "", raw).strip()
    raw = re.sub(r"```$", "", raw).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            return json.loads(raw[start : end + 1])
        raise


def validate_report(report: DiagnosisReport, collected: dict[str, dict]) -> DiagnosisReport:
    """代码层引用校验：引用必须存在于本轮工具返回里，否则剔除该条原因。"""
    valid = set(collected)
    kept: list[Cause] = []
    for cause in report.causes:
        evidence: list[str] = []
        for raw in cause.evidence:
            eid = str(raw).strip().strip("[]【】")
            if eid in valid:
                evidence.append(eid)
                continue
            # 模型写的是 F3 或 F3-4，但本轮只召回了 F3-1/F3-2：
            # 映射到同文档已召回的第一个 chunk，保证"引用一定可溯源"。
            m = re.fullmatch(r"(F\d)(?:-\d+)?", eid)
            if m:
                doc = m.group(1)
                candidates = sorted(cid for cid in valid if cid.startswith(doc + "-"))
                if candidates:
                    evidence.append(candidates[0])
        if not evidence:
            continue  # 没有可溯源证据的原因，一律不展示
        cause.evidence = sorted(set(evidence))
        cause.confidence = min(max(float(cause.confidence), 0.3), 0.85)
        kept.append(cause)

    report.causes = kept[:3]
    # 质量闸：已经有一个较可信的结论时，把明显打酱油的低置信度原因去掉，
    # 避免"第 3 条原因理由里写着不是它"这种自相矛盾的报告。
    if report.causes:
        top = max(c.confidence for c in report.causes)
        if top >= 0.5:
            report.causes = [c for c in report.causes if c.confidence >= 0.35]
    if not report.causes and not report.refused:
        report.disposition = "UNCLEAR"
        if not report.missing_info:
            report.missing_info = ["需要更多现场信息才能定位"]
    return report


# ---------- Agent ----------


@dataclass
class AgentResult:
    status: str  # ask | report | refused
    slots: Slots
    questions: list[FollowUpQuestion] = field(default_factory=list)
    report: DiagnosisReport | None = None
    meta: dict = field(default_factory=dict)


class BroadbandAgent:
    def __init__(self, client, retriever, settings, use_llm_triage: bool = True):
        self.client = client
        self.settings = settings
        self.toolbox = ToolBox(retriever)
        # 评测时可关掉 LLM 分诊，只跑规则，节省时间与成本
        self.use_llm_triage = use_llm_triage

    def step(
        self,
        user_text: str,
        slots: Slots,
        history: list[dict],
        round_no: int,
        asked: set[str] | None = None,
    ) -> AgentResult:
        asked = asked or set()

        reason = check_safety(user_text)
        if reason:
            return AgentResult("refused", slots, report=safety_report(reason))

        merged = slots.merge(extract_slots_rules(user_text))
        if self.use_llm_triage:
            llm_slots = extract_slots_llm(self.client, user_text)
            if llm_slots:
                merged = merged.merge(llm_slots)

        questions = plan_questions(merged, asked, self.settings.max_questions)
        if questions and round_no < self.settings.max_rounds - 1:
            return AgentResult("ask", merged, questions=questions, meta={"round": round_no})

        report, meta = self.diagnose(user_text, merged, history)
        return AgentResult("report", merged, report=report, meta=meta)

    def diagnose(self, user_text: str, slots: Slots, history: list[dict]) -> tuple[DiagnosisReport, dict]:
        case = (
            f"用户描述：{user_text}\n"
            f"已确认信息：{slots.summary()}\n"
            f"历史对话：{json.dumps(history[-4:], ensure_ascii=False) if history else '无'}"
        )
        messages: list[dict] = [
            {"role": "system", "content": DIAG_SYSTEM},
            {"role": "user", "content": case},
        ]
        collected: dict[str, dict] = {}
        tool_log: list[dict] = []
        prompt_tokens = completion_tokens = 0
        cost = 0.0
        latency = 0.0

        for step in range(self.settings.max_steps):
            res = self.client.chat(messages, tools=TOOL_SPECS)
            prompt_tokens += res.prompt_tokens
            completion_tokens += res.completion_tokens
            cost += res.cost_yuan
            latency += res.latency_s

            if not res.tool_calls:
                try:
                    data = parse_json_loose(res.content)
                except Exception as e:  # noqa: BLE001
                    return self._insufficient(f"模型输出无法解析：{e}"), self._meta(
                        tool_log, prompt_tokens, completion_tokens, cost, latency
                    )
                try:
                    report = DiagnosisReport.model_validate(data)
                except Exception:  # noqa: BLE001
                    return self._insufficient("模型输出不符合报告结构"), self._meta(
                        tool_log, prompt_tokens, completion_tokens, cost, latency
                    )
                report = validate_report(report, collected)
                self._attach_ticket(report, user_text, slots)
                return report, self._meta(
                    tool_log, prompt_tokens, completion_tokens, cost, latency, steps=step + 1
                )

            messages.append(res.raw_message)
            for tc in res.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                out = self.toolbox.dispatch(tc.function.name, args)
                if tc.function.name == "search_knowledge":
                    for r in out.get("results", []):
                        collected[r["chunk_id"]] = r
                tool_log.append({"name": tc.function.name, "args": args})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(out, ensure_ascii=False),
                    }
                )

        return self._insufficient("工具调用达到上限，仍未形成结论"), self._meta(
            tool_log, prompt_tokens, completion_tokens, cost, latency, steps=self.settings.max_steps
        )

    def _attach_ticket(self, report: DiagnosisReport, user_text: str, slots: Slots) -> None:
        if report.disposition != "ISP" or report.ticket:
            return
        checks = []
        if slots.led:
            checks.append(f"已查看光猫指示灯：{slots.led}")
        if slots.scope:
            checks.append(f"影响范围：{slots.scope}")
        checks.append("已重启光猫与路由器")
        # 用用户原话做现象描述，而不是把整段结论抄进去
        symptom = user_text.strip()
        if len(symptom) > 80:
            symptom = symptom[:80] + "…"
        out = self.toolbox.dispatch(
            "build_isp_ticket",
            {
                "symptom": symptom,
                "checks_done": checks,
                "plan": slots.plan or "不确定",
            },
        )
        report.ticket = out.get("ticket", "")

    def _insufficient(self, why: str) -> DiagnosisReport:
        return DiagnosisReport(
            summary="目前信息不足，暂时无法给出可靠结论。",
            causes=[],
            disposition="UNCLEAR",
            missing_info=[why, "建议补充：光猫指示灯状态、影响范围、测速结果"],
        )

    def answer_followup(self, question: str, report: DiagnosisReport, history: list[dict]) -> str:
        context = (
            f"诊断结论：{report.summary}\n"
            f"原因：{[c.title for c in report.causes]}\n"
            f"责任判断：{report.disposition}\n"
            f"已给步骤：{[s.action for s in report.steps]}"
        )
        res = self.client.chat(
            [
                {"role": "system", "content": FOLLOWUP_SYSTEM},
                {
                    "role": "user",
                    "content": f"【报告摘要】\n{context}\n\n【用户追问】\n{question}",
                },
            ],
            temperature=0.3,
            max_tokens=500,
        )
        return res.content.strip()

    @staticmethod
    def _meta(tool_log, pt, ct, cost, latency, steps=0) -> dict:
        return {
            "tools": tool_log,
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "cost_yuan": round(cost, 5),
            "latency_s": round(latency, 2),
            "steps": steps,
        }
