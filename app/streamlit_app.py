"""宽带医生 Streamlit 页面。

部署到 Streamlit Cloud 时，在 App 的 Secrets 里配置：
    LLM_API_KEY = "sk-..."
    LLM_BASE_URL = "https://api.deepseek.com"
    LLM_MODEL = "deepseek-chat"
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Streamlit Cloud 的 secrets 不会自动进环境变量，这里手动注入
try:
    for _k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        if _k in st.secrets:
            os.environ[_k] = str(st.secrets[_k])
except Exception:  # noqa: BLE001 - 本地没有 secrets.toml 时正常
    pass

from netroot.agent import BroadbandAgent  # noqa: E402
from netroot.config import get_settings  # noqa: E402
from netroot.llm import LLMClient  # noqa: E402
from netroot.retrieval import build_retriever  # noqa: E402
from netroot.schemas import DiagnosisReport, Slots  # noqa: E402
from netroot.trace import log_run  # noqa: E402

st.set_page_config(page_title="宽带医生", page_icon="🩺", layout="centered")


@st.cache_resource
def get_agent():
    settings = get_settings()
    client = LLMClient(settings)
    retriever = build_retriever(ROOT / "data" / "knowledge")
    return BroadbandAgent(client, retriever, settings), settings


EXAMPLES = [
    "光猫光信号灯变红了，重启也没用，手机电脑全上不了网",
    "家里移动1000兆，晚上八点看视频一直转圈，所有设备都这样，测速只有200兆",
    "卧室关上门 WiFi 就断了，客厅没问题",
    "刚升级千兆，电脑插网线测速只有95兆",
]


def init_state() -> None:
    defaults = {
        "messages": [],
        "slots": Slots(),
        "asked": set(),
        "history": [],
        "pending": [],
        "report": None,
        "origin": "",
        "round_no": 0,
        "meta": {},
        "feedback_sent": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def reset() -> None:
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def save_feedback(rating: int, comment: str) -> None:
    path = ROOT / "data" / "feedback.jsonl"
    row = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "rating": rating,
        "comment": comment,
        "case": st.session_state.get("origin", "")[:120],
        "disposition": (
            st.session_state.report.disposition if st.session_state.get("report") else None
        ),
    }
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def run_agent(user_text: str) -> None:
    agent, _ = get_agent()
    st.session_state.messages.append({"role": "user", "content": user_text})
    if not st.session_state.origin:
        st.session_state.origin = user_text
        st.session_state.slots = Slots()
        st.session_state.asked = set()

    text = st.session_state.origin
    if st.session_state.history:
        text += "；补充：" + "；".join(
            f"{k}={v}" for h in st.session_state.history for k, v in h["answers"].items()
        )

    result = agent.step(
        text,
        st.session_state.slots,
        st.session_state.history,
        st.session_state.round_no,
        st.session_state.asked,
    )

    if result.status == "ask":
        st.session_state.pending = result.questions
        st.session_state.slots = result.slots
        st.session_state.round_no += 1
        st.session_state.messages.append(
            {"role": "assistant", "content": "\n".join(q.question for q in result.questions)}
        )
        return

    st.session_state.pending = []
    st.session_state.report = result.report
    st.session_state.meta = result.meta
    st.session_state.messages.append(
        {"role": "assistant", "content": result.report.to_markdown()}
    )
    log_run(
        {
            "case": "streamlit",
            "user_text": st.session_state.origin,
            "slots": result.slots.model_dump(),
            "report": result.report.model_dump(),
            "meta": result.meta,
        }
    )


def render_questions() -> None:
    questions = st.session_state.pending
    if not questions:
        return
    with st.form("followup_form", clear_on_submit=True):
        st.caption("为了判断更准，先确认两件事：")
        answers: dict[str, str] = {}
        for q in questions:
            answers[q.slot] = st.radio(
                q.question, q.options, key=f"q_{q.slot}_{st.session_state.round_no}"
            )
        submitted = st.form_submit_button("提交，继续诊断", type="primary")
    if submitted:
        agent, _ = get_agent()
        st.session_state.asked.update(answers)
        st.session_state.slots = st.session_state.slots.model_copy(update=answers)
        st.session_state.history.append({"answers": answers})
        st.session_state.messages.append(
            {"role": "user", "content": "；".join(f"{k}：{v}" for k, v in answers.items())}
        )
        text = st.session_state.origin + "；补充：" + "；".join(
            f"{k}={v}" for k, v in answers.items()
        )
        st.session_state.round_no += 1
        result = agent.step(
            text,
            st.session_state.slots,
            st.session_state.history,
            st.session_state.round_no,
            st.session_state.asked,
        )
        if result.status == "ask" and st.session_state.round_no < 3:
            st.session_state.pending = result.questions
            st.session_state.slots = result.slots
            st.session_state.messages.append(
                {"role": "assistant", "content": "\n".join(q.question for q in result.questions)}
            )
        else:
            st.session_state.pending = []
            st.session_state.report = result.report
            st.session_state.meta = result.meta
            st.session_state.messages.append(
                {"role": "assistant", "content": result.report.to_markdown()}
            )
        st.rerun()


def render_report(report: DiagnosisReport) -> None:
    st.markdown(report.to_markdown())
    if report.ticket:
        st.code(report.ticket, language=None)
    meta = st.session_state.get("meta") or {}
    if meta:
        st.caption(
            f"工具调用 {len(meta.get('tools', []))} 次｜用时 {meta.get('latency_s')}s｜"
            f"成本 ¥{meta.get('cost_yuan')}"
        )


def render_feedback() -> None:
    if not st.session_state.report or st.session_state.feedback_sent:
        return
    with st.form("feedback_form"):
        st.caption("这份诊断对你有帮助吗？（1 分钟，帮我把工具做得更准）")
        rating = st.slider("评分", 1, 5, 4)
        comment = st.text_area("哪里不清楚，或哪里说错了？", height=80)
        ok = st.form_submit_button("提交反馈")
    if ok:
        save_feedback(rating, comment)
        st.session_state.feedback_sent = True
        st.success("谢谢！你的反馈会直接用来改下一版。")


def main() -> None:
    init_state()

    st.title("🩺 宽带医生")
    st.caption("用大白话描述问题，帮你判断是自家设备、还是运营商线路的问题。")

    with st.sidebar:
        st.subheader("试试这些")
        for i, ex in enumerate(EXAMPLES):
            if st.button(ex, key=f"ex{i}", use_container_width=True):
                reset()
                init_state()
                run_agent(ex)
                st.rerun()
        st.divider()
        if st.button("重新开始", use_container_width=True):
            reset()
            st.rerun()
        st.divider()
        st.caption(
            "说明：不做真实测速，也无法远程操作你的设备。"
            "建议仅供参考，涉及拆机、改光猫设置请联系运营商。"
        )

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"], avatar="🩺" if msg["role"] == "assistant" else "🧑"):
            st.markdown(msg["content"])

    if st.session_state.report and not st.session_state.pending:
        render_feedback()

    if st.session_state.pending:
        render_questions()
        return

    placeholder = (
        "还有疑问可以继续问，比如「为什么让我改 DNS？」"
        if st.session_state.report
        else "例如：晚上八点看视频一直转圈，白天好好的"
    )
    prompt = st.chat_input(placeholder)
    if not prompt:
        return

    if st.session_state.report and not st.session_state.pending:
        # 已有报告时，输入作为追问，不重新诊断
        agent, _ = get_agent()
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.spinner("正在看你的问题…"):
            answer = agent.answer_followup(prompt, st.session_state.report, st.session_state.history)
        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.rerun()

    if len(prompt) > 300:
        st.warning("描述太长了，建议先说一下最主要的现象（一两句话即可）。")

    with st.spinner("正在分析…"):
        run_agent(prompt)
    st.rerun()


if __name__ == "__main__":
    main()
