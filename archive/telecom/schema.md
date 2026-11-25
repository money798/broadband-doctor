# 数据字段说明（schema）

## 1. 根因分类（9 类，评测的唯一标签体系）

| ID | 根因 | 对应手册 | 典型告警码 |
|---|---|---|---|
| R1 | 光模块/光纤链路故障 | K1 | ALM-10021, ALM-10022 |
| R2 | 天馈系统驻波比异常 | K2 | ALM-21035 |
| R3 | 传输链路闪断/丢包 | K3 | ALM-30012, ALM-30013 |
| R4 | 时钟同步失步 | K4 | ALM-30055, ALM-30056 |
| R5 | 板卡/硬件故障 | K5 | ALM-40010, ALM-40011, ALM-40012 |
| R6 | 电源/环境异常 | K6 | ALM-50008, ALM-50009, ALM-50010 |
| R7 | 参数配置/邻区异常 | K7 | ALM-60002, ALM-60003 |
| R8 | 容量/资源拥塞 | K8 | ALM-60088, ALM-60089 |
| R9 | 上行干扰 | K9 | ALM-70014, ALM-70015 |

**两组必须覆盖的易混淆对**：R2 ↔ R9（VSWR 是否异常）、R1 ↔ R5（是否有复位/心跳丢失）。

## 2. knowledge/*.md

- 一个文件 = 一个根因手册，按 `## ` 二级标题切成 chunk。
- 文件内必须有 `适用告警码：` 一行，检索层据此做硬过滤。
- chunk_id 规则：`K2-3`（文件序号-章节序号），引用校验用这个 ID。

## 3. cases.jsonl（历史工单，用于相似案例检索）

```json
{
  "case_id": "C001",
  "alarm_code": "ALM-21035",
  "ne_type": "RRU",
  "site_id": "SITE-0417",
  "symptom": "驻波比 2.1，上行底噪抬升 6dB，同站其他小区正常",
  "root_cause": "R2",
  "resolution_steps": ["远程读取VSWR", "现场处理馈线接头防水", "复测VSWR"],
  "duration_min": 95,
  "closed_at": "2026-10-12"
}
```

## 4. alarms.jsonl（告警样本，用于演示与站点历史）

```json
{
  "alarm_id": "A0001",
  "alarm_code": "ALM-21035",
  "alarm_name": "驻波比异常",
  "ne_type": "RRU",
  "site_id": "SITE-0417",
  "cell_id": "SITE-0417-2",
  "severity": "critical",
  "occur_time": "2026-11-24T03:12:00+08:00",
  "clear_time": null,
  "additional_info": "VSWR=2.1，上行底噪抬升6dB"
}
```

## 5. eval_set.jsonl（评测集，D5 使用）

```json
{
  "case_id": "E01",
  "alarm_text": "...",
  "gold_root_cause": "R2",
  "acceptable_root_causes": ["R2"],
  "gold_evidence_hint": ["K2"],
  "difficulty": "easy",
  "note": "易与 R9 混淆，区分点是 VSWR 是否异常"
}
```

## 6. 标注规则（评测集必须遵守）

1. `gold_root_cause` 取 R1–R9；对抗样本若"本该拒答"（信息不足、未知告警码），填 `INSUFFICIENT`，此时 `acceptable_root_causes` 为空数组。
2. 若症状确实同时支持两个根因，允许 `acceptable_root_causes` 列两个，但 `gold_root_cause` 写更可能的那个。
3. 对抗样本 `difficulty` 记为 `adversarial`，`gold_root_cause` 仍要填（考的是"该拒答还是该给结论"）。
4. 评测集不能直接复用工单的 `symptom` 原文，必须改写措辞。
