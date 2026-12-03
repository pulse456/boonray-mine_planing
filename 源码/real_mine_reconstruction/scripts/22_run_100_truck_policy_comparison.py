"""Run 100-truck comparison for Basic, Rolling, and tuned OR-Tools policies."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
POLICY_SCRIPT = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
LAYER7_SCRIPT = TASK_ROOT / "scripts" / "20_tune_ortools_objective.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def delta(kpi: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "total_tons_delta": round(kpi["total_tons"] - baseline["total_tons"], 3),
        "total_tons_pct": round((kpi["total_tons"] / baseline["total_tons"] - 1.0) * 100.0, 2),
        "completed_trips_delta": kpi["completed_trips"] - baseline["completed_trips"],
        "truck_queue_min_delta": round(kpi["truck_queue_min"] - baseline["truck_queue_min"], 3),
        "swap_queue_min_delta": round(kpi["swap_queue_min"] - baseline["swap_queue_min"], 3),
        "low_soc_events_delta": kpi["low_soc_events"] - baseline["low_soc_events"],
    }


def compact(kpi: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "policy",
        "truck_count",
        "total_tons",
        "completed_trips",
        "coal_tons",
        "spoil_tons",
        "truck_queue_min",
        "load_queue_min",
        "dump_queue_min",
        "swap_queue_min",
        "low_soc_events",
        "preventive_swap_count",
        "forced_swap_count",
        "swap_count",
        "truck_productive_utilization_pct",
        "avg_queue_min_per_completed_trip",
        "tons_per_truck",
    ]
    return {key: kpi.get(key) for key in keys}


def write_report(result: dict[str, Any]) -> None:
    policies = result["policies"]
    rolling = policies["rolling"]
    basic = policies["basic"]
    lines = [
        "# 100 车策略对比结论",
        "",
        "## 实验条件",
        "",
        "- 车辆数：100",
        "- 班次：21 小时",
        "- 真实路网：5,710 个约 30m 路段",
        "- 卸载点：按现场补充信息建模为可多车并行卸载，因此 `dump_queue_min = 0`",
        "- 对比策略：Basic Rule、Rolling Optimization、OR-Tools 产量优先、OR-Tools 安全优先",
        "",
        "## KPI 汇总",
        "",
        "| 策略 | 总产量 t | 趟次 | 总排队 min | 装车排队 min | 换电排队 min | 低 SOC | 单车产量 t |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ["basic", "rolling", "ortools_score", "ortools_safe"]:
        kpi = policies[name]
        lines.append(
            f"| {result['labels'][name]} | {kpi['total_tons']:,.0f} | {kpi['completed_trips']:,} | "
            f"{kpi['truck_queue_min']:,.3f} | {kpi['load_queue_min']:,.3f} | {kpi['swap_queue_min']:,.3f} | "
            f"{kpi['low_soc_events']} | {kpi['tons_per_truck']:,.1f} |"
        )
    lines.extend(["", "## 相对 Rolling", ""])
    for name in ["ortools_score", "ortools_safe"]:
        lines.extend([
            f"### {result['labels'][name]}",
            "",
            "```json",
            json.dumps(delta(policies[name], rolling), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    lines.extend(["## 相对 Basic", ""])
    for name in ["rolling", "ortools_score", "ortools_safe"]:
        lines.extend([
            f"### {result['labels'][name]}",
            "",
            "```json",
            json.dumps(delta(policies[name], basic), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    best_safe = policies["ortools_safe"]
    lines.extend([
        "## 结论",
        "",
        f"100 车下，安全优先 OR-Tools 配置 `{result['configs']['ortools_safe']['name']}` 产量为 {best_safe['total_tons']:,.0f} t，低 SOC 风险为 {best_safe['low_soc_events']}。",
        "",
        "如果 100 车下低 SOC 风险明显增加，说明 50 车调出来的参数不能直接外推到 100 车，需要再做 100 车专门的安全约束搜索。",
    ])
    (TASK_ROOT / "docs" / "100_truck_policy_comparison.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_module(POLICY_SCRIPT, "policy_100_compare")
    layer7 = load_module(LAYER7_SCRIPT, "layer7_100_runner")
    score_config = load_json(TASK_ROOT / "configs" / "layer7_best_score_objective.json")
    safe_config = load_json(TASK_ROOT / "configs" / "layer8_best_safe_objective.json")
    score_config.pop("selection_reason", None)
    safe_config.pop("selection_reason", None)

    started = time.perf_counter()
    basic_rolling = policy_mod.compare(truck_count=100, suffix="_100")
    score_case = layer7.run_config(score_config, 100, "truck100_score")
    safe_case = layer7.run_config(safe_config, 100, "truck100_safe")
    elapsed = time.perf_counter() - started

    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(elapsed, 3),
            "truck_count": 100,
            "parallel_unloading": True,
            "note": "100-truck comparison under parallel dump unloading constraints.",
        },
        "labels": {
            "basic": "Basic Rule",
            "rolling": "Rolling Optimization",
            "ortools_score": f"OR-Tools score-first ({score_config['name']})",
            "ortools_safe": f"OR-Tools safety-first ({safe_config['name']})",
        },
        "configs": {
            "ortools_score": score_config,
            "ortools_safe": safe_config,
        },
        "policies": {
            "basic": compact(basic_rolling["policies"]["basic"]),
            "rolling": compact(basic_rolling["policies"]["rolling"]),
            "ortools_score": compact(score_case["kpi"]),
            "ortools_safe": compact(safe_case["kpi"]),
        },
        "deltas_vs_rolling": {},
        "deltas_vs_basic": {},
    }
    for name in ["ortools_score", "ortools_safe"]:
        result["deltas_vs_rolling"][name] = delta(result["policies"][name], result["policies"]["rolling"])
    for name in ["rolling", "ortools_score", "ortools_safe"]:
        result["deltas_vs_basic"][name] = delta(result["policies"][name], result["policies"]["basic"])

    write_json(TASK_ROOT / "outputs" / "100_truck_policy_comparison.json", result)
    write_report(result)
    print(json.dumps({
        name: {
            "total_tons": kpi["total_tons"],
            "truck_queue_min": kpi["truck_queue_min"],
            "swap_queue_min": kpi["swap_queue_min"],
            "low_soc_events": kpi["low_soc_events"],
        }
        for name, kpi in result["policies"].items()
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
