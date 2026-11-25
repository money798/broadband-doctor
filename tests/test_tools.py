"""工具层测试：不起模型，纯确定性逻辑。"""

from netroot.tools import build_isp_ticket, estimate_bandwidth, lookup_led


def test_estimate_bandwidth_insufficient():
    out = estimate_bandwidth(
        ["4K视频", "4K视频", "网课", "在线游戏", "云盘下载"], devices=4, plan="100M"
    )
    assert out["plan_mbps"] == 100
    assert out["verdict"] == "不够"
    assert out["recommend_plan"] != "100M"


def test_estimate_bandwidth_sufficient():
    out = estimate_bandwidth(["1080p 视频"], devices=1, plan="500M")
    assert out["verdict"] == "够用"


def test_lookup_led_red():
    out = lookup_led("光猫", "光信号", "红灯常亮")
    assert out["found"] is True
    assert "线路" in out["meaning"] or "光" in out["meaning"]


def test_lookup_led_unknown():
    out = lookup_led("光猫", "不存在的灯", "红灯")
    assert out["found"] is False


def test_build_isp_ticket_contains_key_fields():
    out = build_isp_ticket("全网断", ["已重启光猫"], "移动 100M", "周末")
    text = out["ticket"]
    assert "故障现象" in text and "已排查" in text
    assert "移动 100M" in text and "周末" in text
