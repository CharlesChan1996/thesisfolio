"""自愿记录预测的验证与校准（v0.7.0，独立选做）。

只评估用户明确提交的可检验判断：提交时冻结原话、方向/概率、基准、
到期条件、价格口径与分组（主题/信心快照），改判新建记录、旧判断
不串组。模型推测与提交者无法判明的旧记录可结算留痕，但不进可信
统计与校准，单列说明原因。校准只对明确概率且可判定的事件做；
样本不足时只显示原始记录与局限，不生成肯定结论。复盘建议须用户
采纳才写入自己的判断，不自动修改研究提示或历史结论。

关闭统计（不用 stats）只保留原始研究记录和可查的结果；无需等待
一个季度或达到预测数门槛才启用记录与验证。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

# 低于此样本数只展示原始记录与局限，不下肯定结论（记录/验证本身无门槛）
MIN_ASSESSMENT_SAMPLE = 10
ORIGINS = ("user", "model", "legacy")
CALIBRATION_BINS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1.0))

SCHEMA_V9 = """
CREATE TABLE IF NOT EXISTS prediction_review_suggestion (
    id TEXT PRIMARY KEY,
    prediction_id TEXT,
    thesis_id TEXT,
    text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'proposed',
    decision_id TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (prediction_id) REFERENCES prediction(id)
);
"""

# schema v9 给 prediction 增加的冻结列（迁移只加列，旧行 origin 标 legacy）
PREDICTION_V9_COLUMNS = (
    ("statement", "TEXT"), ("probability", "REAL"), ("origin", "TEXT"),
    ("caliber_json", "TEXT"), ("supersedes_id", "TEXT"),
    ("frozen_topic", "TEXT"), ("frozen_confidence", "REAL"),
)

EXCLUDED_LABELS = {
    "not_user_submitted": "非用户明确提交（模型推测或旧记录提交者无法判明），不进可信统计",
    "manual_outcome": "人工填报结果，未经确定性验证，单列待核对",
    "legacy_outcome": "旧结果无法核验，单列待核对",
    "expired_unverified": "已到期但无已验证结果（缺到期价/材料不齐/时间不明，见 verify 原因）",
    "not_due": "未到期，尚无结果",
    "unverified": "尚无已验证结果",
}


def input_fingerprint(prediction: dict, provenance: dict,
                      window_rows: list[dict]) -> str:
    """结算输入指纹：预测条款 + 实际用到的根 + 口径 + 数据集版本。

    同一输入重跑指纹一致（不重复计数）；数据修订后指纹变化，
    新结果与旧结果并存可回查。概率/原话不影响结算，不入指纹。
    """
    payload = {
        "terms": {k: prediction.get(k) for k in
                  ("symbol", "direction", "baseline_at", "baseline_price",
                   "target_low", "target_high", "expiry", "interval",
                   "settlement_rule")},
        "identity": provenance.get("identity"),
        "caliber": provenance.get("caliber"),
        "dataset": provenance.get("dataset"),
        "baseline_bar_at": provenance.get("baseline_bar_at"),
        "baseline_price": provenance.get("baseline_price"),
        "end_at": provenance.get("end_at"),
        "end_price": provenance.get("end_price"),
        "window": [[str(r.get("datetime")), r.get("close_price"),
                    r.get("low_price"), r.get("high_price")]
                   for r in window_rows],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def calibration(samples: list[dict]) -> dict:
    """仅明确概率 + 可判定（direction_hit 非空）的样本做校准。"""
    usable = [s for s in samples
              if s.get("probability") is not None
              and s.get("direction_hit") is not None]
    n = len(usable)
    bins = []
    for lo, hi in CALIBRATION_BINS:
        in_bin = [s for s in usable
                  if lo <= float(s["probability"]) < hi
                  or (hi == 1.0 and float(s["probability"]) == 1.0)]
        bins.append({
            "label": f"{lo:.2f}-{hi:.2f}", "lo": lo, "hi": hi,
            "n": len(in_bin),
            "mean_probability": (sum(float(s["probability"]) for s in in_bin)
                                 / len(in_bin)) if in_bin else None,
            "observed_rate": (sum(int(s["direction_hit"]) for s in in_bin)
                              / len(in_bin)) if in_bin else None,
            "prediction_ids": [s["prediction_id"] for s in in_bin],
        })
    brier = (sum((float(s["probability"]) - int(s["direction_hit"])) ** 2
                 for s in usable) / n) if n else None
    sufficient = n >= MIN_ASSESSMENT_SAMPLE
    conclusion = None
    if sufficient:
        conclusion = (f"明确概率样本 {n} 条，Brier 分数 {brier:.3f}"
                      "（越低越好）；各概率段的平均概率与实际命中率见 bins，"
                      "逐条可回查 prediction_ids。")
    return {
        "n": n, "brier": brier, "bins": bins,
        "sufficient": sufficient, "conclusion": conclusion,
        "limitations": ([] if sufficient else
                        [f"明确概率且已验证的样本 {n} 条，少于 "
                         f"{MIN_ASSESSMENT_SAMPLE} 条，只显示原始记录，"
                         "不生成校准结论"]),
    }


def assessment(n: int, hits: int, excluded_count: int) -> dict:
    """样本不足不生成肯定结论；原始命中数照实显示。"""
    sufficient = n >= MIN_ASSESSMENT_SAMPLE
    limitations = []
    if not sufficient:
        limitations.append(
            f"已验证的用户预测样本 {n} 条，少于 {MIN_ASSESSMENT_SAMPLE} 条，"
            "只显示原始记录与命中数，不生成肯定结论")
    if excluded_count:
        limitations.append(
            f"另有 {excluded_count} 条未纳入（原因逐条见 excluded），"
            "命中率不代表全部判断")
    conclusion = None
    if sufficient:
        conclusion = (f"已验证用户预测 {n} 条，命中 {hits} 条"
                      f"（{hits / n:.1%}）；分组与逐条证据见 samples。")
    return {"sufficient": sufficient, "conclusion": conclusion,
            "limitations": limitations,
            "min_sample": MIN_ASSESSMENT_SAMPLE}


def decode_prediction(row: dict) -> dict:
    out = dict(row)
    raw = out.get("caliber_json")
    if isinstance(raw, str) and raw:
        try:
            out["caliber"] = json.loads(raw)
        except json.JSONDecodeError:
            out["caliber"] = None
    elif "caliber" not in out:
        out["caliber"] = None
    if not out.get("origin"):
        out["origin"] = "legacy"
    return out
