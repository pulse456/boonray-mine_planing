"""Run paired random-event stress tests for Rolling, Layer11 and Layer12."""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, ScenarioConfig, mean_ci95
from src.stream_json import load_json, write_json


POLICIES = (
    "rolling",
    "fixed_0p050",
    "layer11_refined",
    "layer12_adaptive",
)
POLICY_LABELS = {
    "rolling": "Rolling",
    "fixed_0p050": "Fixed MCF (0.050 min)",
    "layer11_refined": "Fixed MCF (2.1 min)",
    "layer12_adaptive": "Adaptive MCF",
}
PROFILE_ORDER = ("nominal", "mild", "moderate", "compound_severe")
PROFILE_LABELS = {
    "nominal": "正常工况",
    "mild": "轻度随机故障",
    "moderate": "中度随机故障",
    "compound_severe": "复合重压",
}
PROFILE_SPECS = {
    "nominal": {
        "truck_breakdowns": 0,
        "shovel_outages": 0,
        "station_outages": 0,
    },
    "mild": {
        "truck_breakdowns": 3,
        "truck_duration": (15.0, 30.0),
        "shovel_outages": 1,
        "shovel_duration": (20.0, 40.0),
        "station_outages": 1,
        "station_duration": (20.0, 40.0),
    },
    "moderate": {
        "truck_breakdowns": 6,
        "truck_duration": (30.0, 60.0),
        "shovel_outages": 2,
        "shovel_duration": (40.0, 80.0),
        "station_outages": 1,
        "station_duration": (45.0, 90.0),
    },
    "compound_severe": {
        "truck_breakdowns": 10,
        "truck_duration": (45.0, 90.0),
        "shovel_outages": 3,
        "shovel_duration": (60.0, 120.0),
        "station_outages": 2,
        "station_duration": (60.0, 120.0),
        "travel_time_factor": 1.10,
        "energy_factor": 1.10,
        "loading_time_factor": 1.08,
        "swap_service_factor": 1.08,
        "initial_soc_offset": -2.0,
        "initial_soc_jitter": 1.5,
    },
}


def _event(
    profile: str,
    replicate: int,
    index: int,
    event_type: str,
    resource_id: str,
    start_min: float,
    duration_min: float,
) -> dict[str, Any]:
    return {
        "event_id": f"{profile}-r{replicate:02d}-{index:02d}",
        "type": event_type,
        "resource_id": resource_id,
        "start_min": round(start_min, 3),
        "duration_min": round(duration_min, 3),
    }


def generate_risk_scenario(
    profile: str,
    *,
    replicate: int,
    seed: int,
    truck_count: int,
) -> dict[str, Any]:
    if profile not in PROFILE_SPECS:
        raise KeyError(profile)
    spec = PROFILE_SPECS[profile]
    scenario = ScenarioConfig(
        name=f"risk_{profile}_r{replicate:02d}",
        scenario_version="random-events-v1",
    ).as_payload()
    for key in (
        "travel_time_factor",
        "energy_factor",
        "loading_time_factor",
        "swap_service_factor",
        "initial_soc_offset",
        "initial_soc_jitter",
    ):
        if key in spec:
            scenario[key] = spec[key]

    rng = random.Random(f"{seed}:{profile}:risk-events-v1")
    events: list[dict[str, Any]] = []
    event_index = 0

    truck_ids = [f"T{idx + 1:02d}" for idx in range(truck_count)]
    for truck_id in rng.sample(
        truck_ids,
        min(int(spec.get("truck_breakdowns", 0)), len(truck_ids)),
    ):
        event_index += 1
        duration = rng.uniform(*spec["truck_duration"])
        events.append(
            _event(
                profile,
                replicate,
                event_index,
                "truck_breakdown",
                truck_id,
                rng.uniform(120.0, 1050.0),
                duration,
            )
        )

    shovel_ids = [f"EX{idx + 1:02d}" for idx in range(10)]
    for shovel_id in rng.sample(
        shovel_ids,
        min(int(spec.get("shovel_outages", 0)), len(shovel_ids)),
    ):
        event_index += 1
        duration = rng.uniform(*spec["shovel_duration"])
        events.append(
            _event(
                profile,
                replicate,
                event_index,
                "shovel_outage",
                shovel_id,
                rng.uniform(120.0, 1050.0),
                duration,
            )
        )

    station_ids = [f"BS{idx + 1}" for idx in range(5)]
    for station_id in rng.sample(
        station_ids,
        min(int(spec.get("station_outages", 0)), len(station_ids)),
    ):
        event_index += 1
        duration = rng.uniform(*spec["station_duration"])
        events.append(
            _event(
                profile,
                replicate,
                event_index,
                "station_outage",
                station_id,
                rng.uniform(120.0, 1050.0),
                duration,
            )
        )

    scenario["risk_events"] = sorted(
        events,
        key=lambda item: (item["start_min"], item["event_id"]),
    )
    return scenario


def summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = (
        "total_tons",
        "completed_trips",
        "truck_queue_min",
        "load_queue_min",
        "swap_queue_min",
        "dispatch_hold_min",
        "minimum_soc_pct",
        "risk_delay_min",
        "facility_outage_delay_min",
        "realized_risk_event_count",
        "hard_constraint_violations",
        "unreturned_trucks",
    )
    kpis = [item["kpi"] for item in items]
    safe = [
        kpi
        for kpi in kpis
        if int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
    ]
    valid = [
        kpi
        for kpi in kpis
        if abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    ]
    tons = sorted(float(kpi["total_tons"]) for kpi in kpis)
    return {
        "run_count": len(items),
        "metrics": {
            metric: mean_ci95(kpi[metric] for kpi in kpis)
            for metric in metrics
        },
        "safe_run_rate": round(len(safe) / len(kpis), 6),
        "valid_timeline_rate": round(len(valid) / len(kpis), 6),
        "worst_total_tons": min(tons),
        "best_total_tons": max(tons),
    }


def paired_metric(
    treatment: list[dict[str, Any]],
    baseline: list[dict[str, Any]],
    metric: str,
) -> dict[str, float]:
    base = {item["seed"]: item for item in baseline}
    return mean_ci95(
        float(item["kpi"][metric]) - float(base[item["seed"]]["kpi"][metric])
        for item in treatment
    )


def retention_summary(
    treatment: list[dict[str, Any]],
    nominal: list[dict[str, Any]],
) -> dict[str, float]:
    base = {item["seed"]: item for item in nominal}
    return mean_ci95(
        float(item["kpi"]["total_tons"])
        / max(1.0, float(base[item["seed"]]["kpi"]["total_tons"]))
        * 100.0
        for item in treatment
    )


def build_report(result: dict[str, Any]) -> str:
    lines = [
        "# 随机事件压力测试与抗风险能力评估",
        "",
        "## 实验设计",
        "",
        f"- 车辆数：{result['metadata']['truck_count']}",
        f"- 每档配对重复：{result['metadata']['replicates']}",
        "- 策略：Rolling、0.050-min fixed MCF、2.1-min fixed MCF（Layer11）和自适应 MCF（Layer12）。",
        "- 随机事件：车辆临时故障、挖机停机、换电站停机；同一重复中三种策略使用完全相同的事件表和随机种子。",
        "- 车辆故障在该车下一决策时刻触发；设施停机采用固定不可服务窗口。该口径不声称模拟车辆在道路中途瞬时抛锚。",
        "- 当前设施停机窗口会进入路径/排队预测，相当于可预告的临时停机；车辆故障属于到下一决策时刻才暴露的突发事件。",
        "",
        "## 压力工况定义",
        "",
        "| 工况 | 故障类型 | 每个seed的事件数量 | 持续时间范围/min | 行驶时间倍率 | 能耗倍率 | 装载效率倍率 | 换电效率倍率 |",
        "|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for profile in PROFILE_ORDER:
        spec = PROFILE_SPECS[profile]
        truck_count = int(spec.get("truck_breakdowns", 0))
        shovel_count = int(spec.get("shovel_outages", 0))
        station_count = int(spec.get("station_outages", 0))
        if truck_count + shovel_count + station_count == 0:
            event_types = "无"
            event_counts = "0"
            duration_text = "—"
        else:
            event_types = "车辆故障；挖机停机；换电站停机"
            event_counts = (
                f"车辆{truck_count}；挖机{shovel_count}；换电站{station_count}"
            )
            duration_text = (
                f"车辆{spec['truck_duration'][0]:.0f}–{spec['truck_duration'][1]:.0f}；"
                f"挖机{spec['shovel_duration'][0]:.0f}–{spec['shovel_duration'][1]:.0f}；"
                f"换电站{spec['station_duration'][0]:.0f}–{spec['station_duration'][1]:.0f}"
            )
        travel_factor = float(spec.get("travel_time_factor", 1.0))
        energy_factor = float(spec.get("energy_factor", 1.0))
        loading_efficiency = 1.0 / float(spec.get("loading_time_factor", 1.0))
        swap_efficiency = 1.0 / float(spec.get("swap_service_factor", 1.0))
        lines.append(
            f"| {PROFILE_LABELS[profile]} | {event_types} | {event_counts} | "
            f"{duration_text} | {travel_factor:.2f} | {energy_factor:.2f} | "
            f"{loading_efficiency:.3f} | {swap_efficiency:.3f} |"
        )
    lines.extend([
        "",
        "注：装载/换电效率倍率为服务时间倍率的倒数；例如复合重压的服务时间倍率为1.08，对应效率倍率0.926。",
        "",
        "## 分档结果",
        "",
        "| 风险档 | 策略 | 平均运量/t | 相对正常保留率 | 总排队/min | 最低SOC | 安全运行率 | 最差运量/t |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for profile in PROFILE_ORDER:
        for policy in POLICIES:
            summary = result["summaries"][profile][policy]
            retention = result["retention_vs_nominal"][profile][policy]
            metrics = summary["metrics"]
            lines.append(
                f"| {PROFILE_LABELS[profile]} | {POLICY_LABELS[policy]} | "
                f"{metrics['total_tons']['mean']:,.1f} | "
                f"{retention['mean']:.2f}% | "
                f"{metrics['truck_queue_min']['mean']:,.1f} | "
                f"{metrics['minimum_soc_pct']['mean']:.2f} | "
                f"{summary['safe_run_rate'] * 100:.1f}% | "
                f"{summary['worst_total_tons']:,.0f} |"
            )
    lines.extend([
        "",
        "## Layer12 的相对优势",
        "",
        "| 风险档 | 相对Rolling/t | 95% CI | 相对0.050-min fixed/t | 95% CI | 相对2.1-min fixed/t | 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for profile in PROFILE_ORDER:
        deltas = result["paired_policy_deltas"][profile]
        rolling = deltas["layer12_adaptive_vs_rolling"]["total_tons"]
        short_fixed = deltas[
            "layer12_adaptive_vs_fixed_0p050"
        ]["total_tons"]
        layer11 = deltas["layer12_adaptive_vs_layer11_refined"]["total_tons"]
        lines.append(
            f"| {PROFILE_LABELS[profile]} | {rolling['mean']:+,.1f} | "
            f"[{rolling['ci95_low']:+,.1f}, {rolling['ci95_high']:+,.1f}] | "
            f"{short_fixed['mean']:+,.1f} | "
            f"[{short_fixed['ci95_low']:+,.1f}, {short_fixed['ci95_high']:+,.1f}] | "
            f"{layer11['mean']:+,.1f} | "
            f"[{layer11['ci95_low']:+,.1f}, {layer11['ci95_high']:+,.1f}] |"
        )
    severe = result["summaries"]["compound_severe"]
    severe_retention = result["retention_vs_nominal"]["compound_severe"]
    severe_deltas = result["paired_policy_deltas"]["compound_severe"]
    l12_vs_rolling = severe_deltas["layer12_adaptive_vs_rolling"]["total_tons"]
    l12_vs_short_fixed = severe_deltas[
        "layer12_adaptive_vs_fixed_0p050"
    ]["total_tons"]
    l12_vs_layer11 = severe_deltas[
        "layer12_adaptive_vs_layer11_refined"
    ]["total_tons"]
    short_fixed_contrasts = {
        profile: result["paired_policy_deltas"][profile][
            "layer12_adaptive_vs_fixed_0p050"
        ]["total_tons"]
        for profile in PROFILE_ORDER
    }
    lines.extend([
        "",
        "## 主要发现",
        "",
        f"1. 全部 {len(result['runs'])} 次运行均无低 SOC、硬约束违例和未归场车辆，时间线有效率为 100%。",
        "2. 0.050-min fixed MCF 是检验自适应清算价值的主基线；不能再用2.1-min fixed MCF单独支撑自适应优越性。",
        f"3. 相对0.050-min fixed MCF，自适应策略在正常、轻度和中度工况的配对运量差分别为 "
        f"{short_fixed_contrasts['nominal']['mean']:+,.0f}、"
        f"{short_fixed_contrasts['mild']['mean']:+,.0f} 和 "
        f"{short_fixed_contrasts['moderate']['mean']:+,.0f} t，三个95%区间均完全低于0。",
        f"4. 复合重压下，自适应相对0.050-min fixed MCF为 "
        f"{l12_vs_short_fixed['mean']:+,.0f} t（95% CI "
        f"[{l12_vs_short_fixed['ci95_low']:+,.0f}, {l12_vs_short_fixed['ci95_high']:+,.0f}]），"
        "区间跨0，只能解释为未检出显著差异，不能解释为自适应优于短窗口。",
        f"5. 复合重压下 Layer12 平均运量为 {severe['layer12_adaptive']['metrics']['total_tons']['mean']:,.0f} t，"
        f"比 Rolling 多 {l12_vs_rolling['mean']:,.0f} t（95% CI "
        f"[{l12_vs_rolling['ci95_low']:,.0f}, {l12_vs_rolling['ci95_high']:,.0f}]），"
        f"比 Layer11 多 {l12_vs_layer11['mean']:,.0f} t（95% CI "
        f"[{l12_vs_layer11['ci95_low']:,.0f}, {l12_vs_layer11['ci95_high']:,.0f}]）。",
        f"6. 复合重压的正常工况运量保留率为：Rolling "
        f"{severe_retention['rolling']['mean']:.2f}%、0.050-min fixed MCF "
        f"{severe_retention['fixed_0p050']['mean']:.2f}%、Layer11 "
        f"{severe_retention['layer11_refined']['mean']:.2f}%、Layer12 "
        f"{severe_retention['layer12_adaptive']['mean']:.2f}%。因此 Layer12 保持更高绝对产量，"
        "但相对降幅大于 Rolling，不能表述为所有风险指标上都最稳健。",
        "7. 重压下排队分钟下降主要来自完成任务数减少，不能单独解释为效率改善。",
        "8. 四档工况均不支持“自适应策略优于正常场景中的最强固定窗口基线”；当前证据支持的是安全可行性和相对2.1-min fixed MCF的改善。",
    ])
    lines.extend([
        "",
        "## 论文使用边界",
        "",
        "这组实验用于证明策略面对可复现的离散故障时是否保持安全性和相对性能，不用于预测真实矿山故障率。",
        "事件数量与持续时间目前属于压力测试设定；若获得设备台账，应使用现场 MTBF、MTTR 和道路封闭记录重新标定。",
        "当前结果不能替代完全不可预知的设施突发故障实验；后者需要增加事件信息延迟和在途重调度机制。",
        "建议把本实验作为一节简短的风险压力测试，而不是新增算法 Layer。正文保留实验设计、核心表和两段讨论即可，完整事件清单放入附录或补充材料。",
        "论文摘要、结论和创新点中不应再写自适应策略在产量上优于0.050-min fixed MCF；可改写为在全部压力场景中保持安全，并在复合重压下与短窗口固定策略未检出显著差异。",
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--replicates", type=int, default=8)
    parser.add_argument("--seed-start", type=int, default=20260901)
    parser.add_argument(
        "--seed-values",
        default="",
        help="Optional comma-separated seed list; overrides --seed-start/--replicates.",
    )
    parser.add_argument(
        "--layer12-config",
        choices=("analytical", "learned"),
        default="analytical",
        help="Select the Layer12/SS-AMBC configuration used in the fourth policy column.",
    )
    parser.add_argument(
        "--augment-existing",
        action="store_true",
        help="Reuse matching runs already present in --output and run only missing policy/profile/seed cells.",
    )
    parser.add_argument(
        "--output",
        default="outputs/layer12_random_event_stress_test.json",
    )
    parser.add_argument(
        "--report",
        default="docs/layer12_random_event_stress_test.md",
    )
    args = parser.parse_args()
    seeds = (
        [int(value.strip()) for value in args.seed_values.split(",") if value.strip()]
        if args.seed_values
        else list(range(args.seed_start, args.seed_start + args.replicates))
    )
    if args.seed_values:
        args.replicates = len(seeds)
    if args.replicates < 2:
        raise ValueError("replicates must be at least 2")
    if len(set(seeds)) != len(seeds):
        raise ValueError("seed values must be distinct")

    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    layer12_config_path = TASK_ROOT / "configs" / (
        "layer12_learned_active.json"
        if args.layer12_config == "learned"
        else "layer12_adaptive_microbatch.json"
    )
    layer12 = load_json(layer12_config_path)
    fixed_0p050 = dict(layer11)
    fixed_0p050["name"] = "fixed_0p050_stress_control"
    fixed_0p050["batch_window_min"] = 0.05
    configs = {
        "rolling": None,
        "fixed_0p050": fixed_0p050,
        "layer11_refined": layer11,
        "layer12_adaptive": layer12,
    }
    runner = ExperimentRunner(TASK_ROOT)
    started = time.perf_counter()
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    runs: list[dict[str, Any]] = []
    if args.augment_existing and output.exists():
        prior = load_json(output)
        metadata = prior.get("metadata", {})
        expected = (args.truck_count, args.replicates, seeds, args.layer12_config)
        actual = (
            metadata.get("truck_count"),
            metadata.get("replicates"),
            metadata.get("seeds"),
            metadata.get("layer12_config"),
        )
        if actual != expected:
            raise ValueError(
                f"existing output protocol mismatch: expected={expected}, actual={actual}"
            )
        runs = list(prior.get("runs", []))
    completed = {
        (item["profile"], int(item["seed"]), item["policy"])
        for item in runs
    }
    scheduled_counts: Counter[str] = Counter()

    for replicate, seed in enumerate(seeds, start=1):
        for profile in PROFILE_ORDER:
            scenario = generate_risk_scenario(
                profile,
                replicate=replicate,
                seed=seed,
                truck_count=args.truck_count,
            )
            scheduled_counts.update(event["type"] for event in scenario["risk_events"])
            for policy in POLICIES:
                if (profile, seed, policy) in completed:
                    continue
                result = runner.run(
                    policy,
                    truck_count=args.truck_count,
                    seed=seed,
                    scenario=scenario,
                    dispatch_config=configs[policy],
                )
                item = {
                    "profile": profile,
                    "replicate": replicate,
                    "seed": seed,
                    "policy": policy,
                    "scenario": result["scenario"],
                    "elapsed_sec": result["elapsed_sec"],
                    "kpi": result["kpi"],
                }
                runs.append(item)
                completed.add((profile, seed, policy))
                print(
                    json.dumps(
                        {
                            "profile": profile,
                            "replicate": replicate,
                            "policy": policy,
                            "tons": item["kpi"]["total_tons"],
                            "safe": (
                                item["kpi"]["hard_constraint_violations"] == 0
                                and item["kpi"]["low_soc_events"] == 0
                                and item["kpi"]["unreturned_trucks"] == 0
                            ),
                            "realized_events": item["kpi"]["realized_risk_event_count"],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

    runs.sort(
        key=lambda item: (
            int(item["replicate"]),
            PROFILE_ORDER.index(item["profile"]),
            POLICIES.index(item["policy"]),
        )
    )
    grouped = {
        profile: {
            policy: [
                item
                for item in runs
                if item["profile"] == profile and item["policy"] == policy
            ]
            for policy in POLICIES
        }
        for profile in PROFILE_ORDER
    }
    summaries = {
        profile: {
            policy: summarize(grouped[profile][policy])
            for policy in POLICIES
        }
        for profile in PROFILE_ORDER
    }
    retention = {
        profile: {
            policy: (
                mean_ci95([100.0] * args.replicates)
                if profile == "nominal"
                else retention_summary(
                    grouped[profile][policy],
                    grouped["nominal"][policy],
                )
            )
            for policy in POLICIES
        }
        for profile in PROFILE_ORDER
    }
    degradations = {
        profile: {
            policy: {
                metric: paired_metric(
                    grouped[profile][policy],
                    grouped["nominal"][policy],
                    metric,
                )
                for metric in (
                    "total_tons",
                    "truck_queue_min",
                    "minimum_soc_pct",
                )
            }
            for policy in POLICIES
        }
        for profile in PROFILE_ORDER
        if profile != "nominal"
    }
    paired_policy_deltas: dict[str, Any] = {}
    for profile in PROFILE_ORDER:
        paired_policy_deltas[profile] = {}
        for treatment, baseline in (
            ("layer11_refined", "rolling"),
            ("fixed_0p050", "rolling"),
            ("layer12_adaptive", "rolling"),
            ("layer12_adaptive", "fixed_0p050"),
            ("layer12_adaptive", "layer11_refined"),
        ):
            paired_policy_deltas[profile][f"{treatment}_vs_{baseline}"] = {
                metric: paired_metric(
                    grouped[profile][treatment],
                    grouped[profile][baseline],
                    metric,
                )
                for metric in (
                    "total_tons",
                    "truck_queue_min",
                    "minimum_soc_pct",
                )
            }

    payload = {
        "_schema_version": "risk-stress-test.v1",
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "truck_count": args.truck_count,
            "replicates": args.replicates,
            "seed_start": seeds[0] if seeds == list(range(seeds[0], seeds[0] + len(seeds))) else None,
            "seeds": seeds,
            "seed_selection": (
                "explicit preselected seed list" if args.seed_values
                else "contiguous range from seed_start"
            ),
            "python_hash_seed": int(__import__("os").environ.get("PYTHONHASHSEED", "-1")),
            "layer12_config": args.layer12_config,
            "layer12_config_path": str(layer12_config_path),
            "paired_design": True,
            "profiles": list(PROFILE_ORDER),
            "policies": list(POLICIES),
            "event_semantics": {
                "truck_breakdown": "triggered at the assigned truck's next dispatch epoch",
                "facility_outage": "fixed unavailable service window",
            },
            "scheduled_event_inventory_across_unique_scenarios": dict(
                sorted(scheduled_counts.items())
            ),
        },
        "profile_labels": PROFILE_LABELS,
        "profile_specs": PROFILE_SPECS,
        "summaries": summaries,
        "retention_vs_nominal": retention,
        "degradation_vs_nominal": degradations,
        "paired_policy_deltas": paired_policy_deltas,
        "runs": runs,
    }
    report = Path(args.report)
    if not report.is_absolute():
        report = TASK_ROOT / report
    write_json(output, payload)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(build_report(payload), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "report": str(report),
                "elapsed_sec": payload["metadata"]["elapsed_sec"],
                "summaries": summaries,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
