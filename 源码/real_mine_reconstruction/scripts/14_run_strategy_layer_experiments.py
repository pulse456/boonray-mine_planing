"""Run layered strategy experiments on the real road-network simulator."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json
from src.real_route_network import RealRouteNetwork


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_comparison_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_comparison_mod"] = module
    spec.loader.exec_module(module)
    return module


def pct_change(new: float, base: float) -> float | None:
    if base == 0:
        return None
    return round((new / base - 1.0) * 100.0, 2)


def improvement(policy: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    return {
        "total_tons_delta": round(policy["total_tons"] - base["total_tons"], 3),
        "total_tons_pct": pct_change(policy["total_tons"], base["total_tons"]),
        "completed_trips_delta": policy["completed_trips"] - base["completed_trips"],
        "truck_queue_min_delta": round(policy["truck_queue_min"] - base["truck_queue_min"], 3),
        "truck_queue_min_reduction_pct": round((1.0 - policy["truck_queue_min"] / base["truck_queue_min"]) * 100.0, 2)
        if base["truck_queue_min"] else None,
        "swap_queue_min_delta": round(policy["swap_queue_min"] - base["swap_queue_min"], 3),
        "low_soc_events_delta": policy["low_soc_events"] - base["low_soc_events"],
    }


def run_case(policy_mod, truck_count: int, policies: list[str]) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)
    results = {}
    for policy in policies:
        sim = policy_mod.SmallScaleSimulator(policy, task_summary, route_network)
        results[policy] = sim.run()
    return {
        "truck_count": truck_count,
        "policies": results,
        "improvements_vs_basic": {
            policy: improvement(result, results["basic"])
            for policy, result in results.items()
            if policy != "basic"
        },
        "improvements_vs_rolling": {
            policy: improvement(result, results["rolling"])
            for policy, result in results.items()
            if policy not in {"basic", "rolling"}
        },
    }


def fmt_num(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:,.3f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def policy_table(case: dict[str, Any]) -> str:
    rows = [
        "| 策略 | 总产量 t | 趟次 | 总排队 min | 换电排队 min | 低 SOC | 车辆生产利用率 % |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    labels = {
        "basic": "Layer 0 Basic Rule",
        "rolling": "Layer 0 Rolling Greedy",
        "mpc": "Layer 1 MPC 短时域",
        "auction": "Layer 2 Auction 动态价格",
    }
    for policy, kpi in case["policies"].items():
        rows.append(
            "| {label} | {tons} | {trips} | {queue} | {swap_queue} | {low_soc} | {util} |".format(
                label=labels.get(policy, policy),
                tons=fmt_num(kpi["total_tons"]),
                trips=fmt_num(kpi["completed_trips"]),
                queue=fmt_num(kpi["truck_queue_min"]),
                swap_queue=fmt_num(kpi["swap_queue_min"]),
                low_soc=fmt_num(kpi["low_soc_events"]),
                util=fmt_num(kpi["truck_productive_utilization_pct"]),
            )
        )
    return "\n".join(rows)


def improvement_table(case: dict[str, Any], baseline: str) -> str:
    key = "improvements_vs_basic" if baseline == "basic" else "improvements_vs_rolling"
    rows = [
        f"| 策略 | 相对 {baseline} 产量变化 t | 产量变化 % | 趟次变化 | 总排队变化 min | 总排队下降 % | 换电排队变化 min | 低 SOC 变化 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for policy, imp in case[key].items():
        rows.append(
            "| {policy} | {tons} | {tons_pct} | {trips} | {queue} | {queue_pct} | {swap_queue} | {low_soc} |".format(
                policy=policy,
                tons=fmt_num(imp["total_tons_delta"]),
                tons_pct=fmt_num(imp["total_tons_pct"]),
                trips=fmt_num(imp["completed_trips_delta"]),
                queue=fmt_num(imp["truck_queue_min_delta"]),
                queue_pct=fmt_num(imp["truck_queue_min_reduction_pct"]),
                swap_queue=fmt_num(imp["swap_queue_min_delta"]),
                low_soc=fmt_num(imp["low_soc_events_delta"]),
            )
        )
    return "\n".join(rows)


def write_report(result: dict[str, Any]) -> None:
    docs = TASK_ROOT / "docs"
    docs.mkdir(exist_ok=True)
    lines = [
        "# 分层调度策略升级实验结论",
        "",
        "## 实验对象",
        "",
        "本实验基于真实路网仿真内核：车辆路径、行驶时间和 SOC 消耗均来自 5,710 个 30m 道路段及 `complete_energy_model_table.json`。停车场、挖机、换电站和卸载点吸附到真实路网节点，车辆按最短时间路径运行。",
        "",
        "## 分层定义",
        "",
        "- Layer 0 Basic Rule：固定挖机分配、固定 home station、SOC 阈值换电。",
        "- Layer 0 Rolling Greedy：每车空闲时按当前真实路网时间、队列和 SOC 选择最低即时成本任务。",
        "- Layer 1 MPC 短时域：在 Rolling Greedy 基础上加入下一趟可行性和预计成本，避免只看当前一趟。",
        "- Layer 2 Auction 动态价格：给拥堵挖机、拥堵卸载端和高负载换电站增加动态价格，抑制局部扎堆。",
        "",
        "## 实现增量",
        "",
        "- 在 `13_run_small_scale_policy_comparison.py` 中新增 `mpc` 和 `auction` 策略。",
        "- 新增 `estimate_cycle()`，统一计算真实路网下的一趟运输成本、排队、SOC 和完成时间。",
        "- MPC 策略使用 `当前趟成本 + 0.28 × 下一趟最优可行成本 + SOC 缓冲奖励` 作为评分。",
        "- Auction 策略使用 `基础周期成本 + 队列价格 + 挖机负载价格 + 卸载端负载价格` 作为评分。",
        "",
    ]
    for case in result["cases"]:
        lines.extend([
            f"## {case['truck_count']} 车结果",
            "",
            policy_table(case),
            "",
            f"### 相对 Basic Rule 的改善",
            "",
            improvement_table(case, "basic"),
            "",
            f"### 相对 Rolling Greedy 的改善",
            "",
            improvement_table(case, "rolling"),
            "",
        ])
    lines.extend([
        "## 当前结论",
        "",
        "1. Layer 1/2 已经接入真实路网仿真，可以和 Basic Rule、Rolling Greedy 在同一约束下比较。",
        "2. 如果 MPC 或 Auction 在某个规模下没有超过 Rolling Greedy，说明该层当前参数不够好，而不是框架不能扩展；下一步应做权重搜索和多场景稳健性评估。",
        "3. 50 车规模下排队和换电明显成为瓶颈，因此后续优化不能只追求总产量，还要加入换电站容量、卸载端容量和剥采比约束。",
        "",
        "## 输出文件",
        "",
        "- `outputs/strategy_layer_experiments.json`",
        "- `docs/strategy_layer_experiment_report.md`",
    ])
    (docs / "strategy_layer_experiment_report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_policy_module()
    policies = ["basic", "rolling", "mpc", "auction"]
    cases = [run_case(policy_mod, truck_count, policies) for truck_count in [20, 50]]
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "policies": policies,
            "truck_counts": [20, 50],
            "note": "Layered strategy experiments on the real road-network simulator.",
        },
        "cases": cases,
    }
    write_json(TASK_ROOT / "outputs" / "strategy_layer_experiments.json", result)
    write_report(result)
    print(json.dumps({
        "truck_counts": [case["truck_count"] for case in cases],
        "best_by_total_tons": {
            case["truck_count"]: max(case["policies"].items(), key=lambda item: item[1]["total_tons"])[0]
            for case in cases
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
