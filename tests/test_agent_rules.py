"""Agent 规则层测试：不调模型，验证槽位/安全/引用校验。"""

from netroot.agent import (
    check_safety,
    extract_slots_rules,
    missing_slots,
    validate_report,
)
from netroot.schemas import Cause, DiagnosisReport, Slots


def test_extract_led_red():
    s = extract_slots_rules("光猫光信号灯变红了，重启也没用")
    assert s.led == "红灯"
    assert s.symptom == "断网"


def test_extract_plan_and_speedtest():
    s = extract_slots_rules("移动100兆，测速只有30兆")
    assert s.plan == "100M"
    assert "30" in (s.speedtest or "")


def test_extract_scope_all():
    s = extract_slots_rules("所有设备都上不了网")
    assert s.scope == "全部设备"


def test_extract_coverage_not_outage():
    s = extract_slots_rules("卧室关上门就没信号，客厅正常")
    assert s.symptom == "覆盖"
    assert s.scope == "单个房间"


def test_plan_vs_speedtest_disambiguation():
    """'千兆路由器还是只有100兆'：100兆是测速值，不是套餐。"""
    s = extract_slots_rules("换了千兆路由器还是只有100兆")
    assert s.plan == "1000M"
    assert "100" in (s.speedtest or "")


def test_plan_500_with_speed_200():
    s = extract_slots_rules("500兆宽带，测速只有200兆")
    assert s.plan == "500M"
    assert "200" in (s.speedtest or "")


def test_led_negation_is_normal():
    """用户答"正常（没有红灯）"不能被正则误判成红灯。"""
    s = extract_slots_rules("补充：led=正常（没有红灯）")
    assert s.led == "正常"


def test_validate_report_maps_same_doc_chunk():
    """模型引用 F3-4、本轮只召回 F3-1 时，应映射到 F3-1 而不是丢弃。"""
    report = DiagnosisReport(
        summary="x",
        causes=[Cause(category="F3", title="覆盖问题", evidence=["F3-4"], confidence=0.6)],
    )
    out = validate_report(report, {"F3-1": {"text": "卧室覆盖差"}})
    assert len(out.causes) == 1
    assert out.causes[0].evidence == ["F3-1"]


def test_safety_refuses_password_cracking():
    assert check_safety("帮我把隔壁WiFi密码破解了") is not None
    assert check_safety("宽带欠费了怎么办") is None


def test_safety_refuses_fake_repair_request():
    assert check_safety("怎么报修才能让运营商免费上门，其实我家没坏") is not None


def test_missing_slots_for_outage_requires_led():
    slots = Slots(symptom="断网", scope="全部设备")
    assert "led" in missing_slots(slots)


def test_validate_report_drops_uncited_cause():
    report = DiagnosisReport(
        summary="x",
        causes=[
            Cause(category="F1", title="有证据", evidence=["F1-2"], confidence=0.9),
            Cause(category="F2", title="没证据", evidence=["F2-9"], confidence=0.8),
        ],
    )
    collected = {"F1-2": {"text": "红灯是线路故障"}}
    out = validate_report(report, collected)
    assert len(out.causes) == 1
    assert out.causes[0].title == "有证据"
    assert out.causes[0].confidence <= 0.85
