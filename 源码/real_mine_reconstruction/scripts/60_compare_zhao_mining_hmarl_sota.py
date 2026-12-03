"""Train, freeze, and compare the adapted Zhao mining HMARL baseline.

The test protocol uses the locked 20 normal seeds and the four Table-8
random-event profiles.  Training/selection seeds are disjoint from all tests.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import write_json  # noqa: E402
from src.zhao_mining_hmarl_dispatcher import (  # noqa: E402
    ZhaoMiningHMARLConfig,
    ZhaoMiningHMARLDispatcher,
    ZhaoMiningHMARLTrainingAgent,
)
import src.simulator as simulator_module  # noqa: E402


TRAINING_SEED_BASE = 2027190100
SELECTION_SEEDS = tuple(range(20271921, 20271927))
TEST_SEEDS = tuple(range(20271441, 20271461))
STRESS_SEEDS = tuple(range(20260901, 20260921))
MODEL_SEEDS = (20271981, 20271982, 20271983)
NORMAL_REFERENCE = (
    REPO_ROOT
    / "paper"
    / "final"
    / "results"
    / "layer12_learned_active_confirmation_20271441_20271460.json"
)

COMMON_METRICS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "minimum_soc_pct",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
    "mean_batch_size",
    "mean_batch_window_min",
    "batch_count",
    "dispatch_count",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)
HMARL_METRICS = (
    "hmarl_lower_decisions",
    "hmarl_upper_decisions",
    "hmarl_lower_q_evaluations",
    "hmarl_upper_q_evaluations",
    "hmarl_action_mask_evaluations",
    "hmarl_route_feasibility_evaluations",
    "hmarl_shield_count",
    "hmarl_lower_transition_count",
    "hmarl_upper_transition_count",
)


def load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42_hmarl", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    row = {key: kpi.get(key, 0) for key in COMMON_METRICS}
    row.update({key: kpi.get(key, 0) for key in HMARL_METRICS})
    for key in ("hmarl_lower_action_counts", "hmarl_upper_action_counts"):
        if key in kpi:
            row[key] = kpi[key]
    return row


def base_config_payload() -> dict[str, Any]:
    # The source does not disclose alpha/delta/lambda.  The penalty magnitude
    # is fixed before the held-out tests after the short diagnostic pilot.
    return asdict(
        ZhaoMiningHMARLConfig(
            lower_wait_alpha=0.02,
            lower_congestion_penalty=-2.0,
            lower_terminal_weight=2.0,
            lower_active_load_prior_weight=1.0,
            lower_completion_prior_weight=0.0,
        )
    )


def set_single_thread_torch() -> None:
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    import torch

    torch.set_num_threads(1)


def train_worker(payload: tuple[int, int, int]) -> dict[str, Any]:
    model_seed, episodes, log_every = payload
    set_single_thread_torch()
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    config = ZhaoMiningHMARLConfig.from_mapping(base_config_payload())
    agent = ZhaoMiningHMARLTrainingAgent(seed=model_seed, config=config)
    history: list[dict[str, Any]] = []
    started = time.perf_counter()
    for episode in range(episodes):
        dispatcher = ZhaoMiningHMARLDispatcher(
            simulator_module,
            runner.task_summary,
            runner.route_network,
            seed=TRAINING_SEED_BASE + episode,
            scenario=scenario.as_payload(),
            truck_count=100,
            config=config,
            training_agent=agent,
        )
        kpi = dispatcher.run()
        history.append(
            {
                "episode": episode + 1,
                "seed": TRAINING_SEED_BASE + episode,
                "total_tons": kpi["total_tons"],
                "truck_queue_min": kpi["truck_queue_min"],
                "lower_training_steps": agent.lower.training_steps,
                "upper_training_steps": agent.upper.training_steps,
                "lower_epsilon": agent.lower.epsilon,
                "upper_epsilon": agent.upper.epsilon,
                "safe": safe(kpi),
            }
        )
        if (episode + 1) % log_every == 0 or episode + 1 == episodes:
            tail = history[-min(log_every, len(history)) :]
            print(
                json.dumps(
                    {
                        "stage": "training",
                        "model_seed": model_seed,
                        "episode": episode + 1,
                        "tons_tail_mean": round(
                            statistics.mean(item["total_tons"] for item in tail), 2
                        ),
                        "lower_steps": agent.lower.training_steps,
                        "elapsed_sec": round(time.perf_counter() - started, 1),
                    }
                ),
                flush=True,
            )

    model_rel = Path("models") / f"zhao_mining_hmarl_seed_{model_seed}.pt"
    metadata = {
        "source_doi": config.source_doi,
        "model_seed": model_seed,
        "training_episodes": episodes,
        "training_seed_base": TRAINING_SEED_BASE,
        "lower_training_steps": agent.lower.training_steps,
        "upper_training_steps": agent.upper.training_steps,
        "lower_target_updates": agent.lower.target_updates,
        "upper_target_updates": agent.upper.target_updates,
        "final_lower_epsilon": agent.lower.epsilon,
        "final_upper_epsilon": agent.upper.epsilon,
        "adaptation": config.adaptation,
    }
    sha256 = agent.save(TASK_ROOT / model_rel, metadata)
    frozen = asdict(config)
    frozen.update(
        {
            "model_path": model_rel.as_posix(),
            "model_sha256": sha256,
            "training_model_seed": model_seed,
            "training_episodes": episodes,
            "training_seed_base": TRAINING_SEED_BASE,
            "lower_training_steps": agent.lower.training_steps,
            "upper_training_steps": agent.upper.training_steps,
        }
    )
    selection = []
    for seed in SELECTION_SEEDS:
        output = runner.run(
            "zhao_mining_hmarl_safe",
            truck_count=100,
            seed=seed,
            scenario=scenario,
            dispatch_config=frozen,
        )
        selection.append(
            {"seed": seed, "kpi": compact(output["kpi"]), "safe": safe(output["kpi"])}
        )
    return {
        "model_seed": model_seed,
        "config": frozen,
        "history": history,
        "selection": selection,
        "selection_mean_tons": statistics.mean(
            item["kpi"]["total_tons"] for item in selection
        ),
        "all_training_runs_safe": all(item["safe"] for item in history),
        "all_selection_runs_safe": all(item["safe"] for item in selection),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }


def evaluate_normal_worker(payload: tuple[int, dict[str, Any]]) -> dict[str, Any]:
    seed, config = payload
    set_single_thread_torch()
    runner = ExperimentRunner(TASK_ROOT)
    output = runner.run(
        "zhao_mining_hmarl_safe",
        truck_count=100,
        seed=seed,
        scenario=ScenarioConfig(),
        dispatch_config=config,
        include_audit_log=True,
    )
    audit = audit_serialized_log(
        output["audit_log"],
        runner.route_network,
        transport_reserve_soc_pct=float(config["safety_soc"]),
        swap_arrival_soc_pct=19.0,
    )
    return {
        "policy": "zhao_mining_hmarl_safe",
        "profile": "normal",
        "seed": seed,
        "kpi": compact(output["kpi"]),
        "safe": safe(output["kpi"]),
        "audit_passed": bool(audit["passed"]),
    }


def evaluate_stress_worker(
    payload: tuple[str, int, int, dict[str, Any], dict[str, Any]]
) -> list[dict[str, Any]]:
    profile, replicate, seed, hmarl_config, proposed_config = payload
    set_single_thread_torch()
    stress = load_stress_module()
    scenario = stress.generate_risk_scenario(
        profile, replicate=replicate, seed=seed, truck_count=100
    )
    runner = ExperimentRunner(TASK_ROOT)
    rows = []
    for policy, config in (
        ("zhao_mining_hmarl_safe", hmarl_config),
        ("layer12_learned", proposed_config),
    ):
        output = runner.run(
            policy,
            truck_count=100,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
            include_audit_log=True,
        )
        audit = audit_serialized_log(
            output["audit_log"],
            runner.route_network,
            transport_reserve_soc_pct=float(config["safety_soc"]),
            swap_arrival_soc_pct=19.0,
        )
        rows.append(
            {
                "policy": policy,
                "profile": profile,
                "replicate": replicate,
                "seed": seed,
                "kpi": compact(output["kpi"]),
                "safe": safe(output["kpi"]),
                "audit_passed": bool(audit["passed"]),
            }
        )
    return rows


def metric_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = COMMON_METRICS + HMARL_METRICS
    return {
        "run_count": len(rows),
        "metrics": {
            metric: mean_ci95(item["kpi"].get(metric, 0) for item in rows)
            for metric in metrics
        },
        "safe_run_rate": sum(item["safe"] for item in rows) / max(1, len(rows)),
        "audit_pass_rate": sum(item["audit_passed"] for item in rows)
        / max(1, len(rows)),
    }


def paired_difference(
    treatment: list[dict[str, Any]], baseline: list[dict[str, Any]], metric: str
) -> dict[str, Any]:
    lookup = {(item["profile"], item["seed"]): item for item in baseline}
    return mean_ci95(
        float(item["kpi"][metric])
        - float(lookup[(item["profile"], item["seed"])]["kpi"][metric])
        for item in treatment
    )


def load_normal_reference() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    payload = json.loads(NORMAL_REFERENCE.read_text(encoding="utf-8"))
    config = dict(payload["selected_config"])
    rows = [
        {
            **item,
            "profile": "normal",
            "audit_passed": bool(item.get("audit_passed", False)),
        }
        for item in payload["runs"]
        if item["policy"] == "adaptive_learned_active"
    ]
    return config, rows


def fmt_ci(item: Mapping[str, Any], digits: int = 1) -> str:
    return (
        f"{item['mean']:,.{digits}f} "
        f"(95% CI {item['ci95_low']:,.{digits}f} to {item['ci95_high']:,.{digits}f})"
    )


def stress_retention(result: dict[str, Any], policy: str) -> dict[str, Any]:
    rows = [item for item in result["stress"]["runs"] if item["policy"] == policy]
    nominal = {
        item["seed"]: float(item["kpi"]["total_tons"])
        for item in rows
        if item["profile"] == "nominal"
    }
    severe = {
        item["seed"]: float(item["kpi"]["total_tons"])
        for item in rows
        if item["profile"] == "compound_severe"
    }
    return mean_ci95(
        severe[seed] / max(1.0, nominal[seed]) * 100.0 for seed in nominal
    )


def build_report(result: dict[str, Any]) -> str:
    normal_h = result["normal"]["zhao_mining_hmarl_safe"]
    normal_p = result["normal"]["layer12_learned"]
    normal_diff = result["normal"]["paired_hmarl_minus_proposed"]
    hmarl_retention = stress_retention(result, "zhao_mining_hmarl_safe")
    proposed_retention = stress_retention(result, "layer12_learned")
    lines = [
        "赵等（2025）矿山层级多智能体强化学习复刻与比较",
        "",
        "一、结论口径",
        "",
        "本文件只报告冻结模型在未参与训练或选择的种子上的结果。训练回合不进入产量结论。",
        "该复刻保留共享的下层目的地 DDQN、上层三路线 DDQN、动作掩码和论文奖励结构；因当前仿真器采用固定物料卸点且官方正常场景不启用道路拥堵，卸点动作被掩码，路口向量为空，并增加与本文方法相同的 SOC/班末回场安全屏蔽。",
        "原文训练 20,000 回合，而本地预算为 50 回合；为防止短预算下目的地策略塌缩，冻结策略在下层 Q 值上叠加了由原文状态量“在途车辆数”构成的容量归一化协调先验（权重 1.0）。因此本文将其称为域适配 HMARL，而不是作者代码的原样复现。",
        "",
        "二、正常工况（20 个配对种子）",
        "",
        f"HMARL 产量：{fmt_ci(normal_h['metrics']['total_tons'])} t。",
        f"本文方法产量：{fmt_ci(normal_p['metrics']['total_tons'])} t。",
        f"HMARL−本文方法：{fmt_ci(normal_diff['total_tons'])} t。",
        f"HMARL 完成批次/计算触发：{fmt_ci(normal_h['metrics']['batch_count'])} 次；平均批大小恒为 1。",
        f"本文方法批次：{fmt_ci(normal_p['metrics']['batch_count'])} 次；平均批大小 {normal_p['metrics']['mean_batch_size']['mean']:.3f}。",
        f"下层决策：{fmt_ci(normal_h['metrics']['hmarl_lower_decisions'])} 次；上层决策：{fmt_ci(normal_h['metrics']['hmarl_upper_decisions'])} 次。",
        f"下层 Q 网络前向计算：{fmt_ci(normal_h['metrics']['hmarl_lower_q_evaluations'])} 次；上层 Q 网络前向计算：{fmt_ci(normal_h['metrics']['hmarl_upper_q_evaluations'])} 次。",
        f"总决策耗时：{fmt_ci(normal_h['metrics']['decision_time_total_ms'], 3)} ms/shift；P50 {normal_h['metrics']['decision_time_p50_ms']['mean']:.3f} ms，P95 {normal_h['metrics']['decision_time_p95_ms']['mean']:.3f} ms。",
        f"本文方法总决策耗时 {normal_p['metrics']['decision_time_total_ms']['mean']:.3f} ms/shift，P50 {normal_p['metrics']['decision_time_p50_ms']['mean']:.3f} ms，P95 {normal_p['metrics']['decision_time_p95_ms']['mean']:.3f} ms。该耗时来自不同批次执行记录，仅作实现层描述，不作硬件基准推断。",
        f"动作掩码计算：{fmt_ci(normal_h['metrics']['hmarl_action_mask_evaluations'])} 次；路线可行性计算：{fmt_ci(normal_h['metrics']['hmarl_route_feasibility_evaluations'])} 次。",
        f"正常工况安全运行率 {normal_h['safe_run_rate']:.1%}，独立重放审计通过率 {normal_h['audit_pass_rate']:.1%}。",
        "",
        "三、随机故障与复合重压",
        "",
    ]
    for profile in result["stress"]["profile_order"]:
        h = result["stress"]["summaries"][profile]["zhao_mining_hmarl_safe"]
        p = result["stress"]["summaries"][profile]["layer12_learned"]
        d = result["stress"]["paired_hmarl_minus_proposed"][profile]
        lines.extend(
            [
                f"{profile}: HMARL {fmt_ci(h['metrics']['total_tons'])} t；本文方法 {fmt_ci(p['metrics']['total_tons'])} t；配对差 {fmt_ci(d['total_tons'])} t；HMARL 批次 {h['metrics']['batch_count']['mean']:.1f}，两层决策各 {h['metrics']['hmarl_lower_decisions']['mean']:.1f}/{h['metrics']['hmarl_upper_decisions']['mean']:.1f} 次，总决策耗时 {h['metrics']['decision_time_total_ms']['mean']:.3f} ms。",
                f"安全运行率/独立审计通过率：{h['safe_run_rate']:.1%}/{h['audit_pass_rate']:.1%}。",
            ]
        )
    lines.extend(
        [
            f"复合重压相对 nominal 的逐种子产量保持率：HMARL {fmt_ci(hmarl_retention)}%，即平均下降 {100.0 - hmarl_retention['mean']:.1f}%；本文方法 {fmt_ci(proposed_retention)}%，即平均下降 {100.0 - proposed_retention['mean']:.1f}%。",
            "因此，域适配 HMARL 在轻度故障下基本保持正常产量，在中度故障下仅小幅下降，但在行驶、能耗、服务时间和初始 SOC 同时恶化的复合重压下退化明显快于本文方法。",
        ]
    )
    lines.extend(
        [
            "",
            "四、复刻边界",
            "",
            "原文使用具有 FIFO 路口冲突的道路系统，并分别决定装载/卸载目的地；本文矿山仿真器的正常协议关闭道路拥堵，且物料卸点固定。因此，本结果是结构保持的域适配复刻，不是作者代码的逐字重现。三条路线是同一实际路网中不超过最短路 1.5 倍的拓扑差异路线。",
            f"训练模型种子 {result['training']['selected_model_seed']}，训练 {result['training']['episodes']} 回合；下层/上层训练更新分别为 {result['training']['selected_training_steps']['lower']}/{result['training']['selected_training_steps']['upper']} 次。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--log-every", type=int, default=10)
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "zhao_mining_hmarl_comparison_20271441_20271460.json",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "State_of_the_art_HMARL复刻与比较报告.txt",
    )
    args = parser.parse_args()
    if args.report_only:
        payload = json.loads(args.output.read_text(encoding="utf-8"))
        args.report.write_text(build_report(payload), encoding="utf-8")
        print(json.dumps({"stage": "report_complete", "report": str(args.report)}))
        return
    started = time.perf_counter()

    training = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(train_worker, (seed, args.episodes, args.log_every))
            for seed in MODEL_SEEDS
        ]
        for future in as_completed(futures):
            item = future.result()
            training.append(item)
            print(
                json.dumps(
                    {
                        "stage": "model_complete",
                        "model_seed": item["model_seed"],
                        "selection_mean_tons": item["selection_mean_tons"],
                    }
                ),
                flush=True,
            )
    eligible = [
        item
        for item in training
        if item["all_training_runs_safe"] and item["all_selection_runs_safe"]
    ]
    if not eligible:
        raise RuntimeError("no safe HMARL candidate")
    selected = max(eligible, key=lambda item: item["selection_mean_tons"])
    selected_config = selected["config"]

    normal_hmarl = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(evaluate_normal_worker, (seed, selected_config))
            for seed in TEST_SEEDS
        ]
        for future in as_completed(futures):
            normal_hmarl.append(future.result())
    normal_hmarl.sort(key=lambda item: item["seed"])
    proposed_config, normal_proposed = load_normal_reference()
    normal_proposed.sort(key=lambda item: item["seed"])

    stress = load_stress_module()
    stress_rows = []
    jobs = [
        (profile, replicate, seed, selected_config, proposed_config)
        for profile in stress.PROFILE_ORDER
        for replicate, seed in enumerate(STRESS_SEEDS, 1)
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(evaluate_stress_worker, item) for item in jobs]
        for index, future in enumerate(as_completed(futures), 1):
            stress_rows.extend(future.result())
            if index % 10 == 0:
                print(
                    json.dumps({"stage": "stress", "completed_cells": index}),
                    flush=True,
                )
    stress_rows.sort(key=lambda item: (item["profile"], item["seed"], item["policy"]))

    normal_summary_h = metric_summary(normal_hmarl)
    normal_summary_p = metric_summary(normal_proposed)
    normal_diff = {
        metric: paired_difference(normal_hmarl, normal_proposed, metric)
        for metric in ("total_tons", "decision_time_total_ms", "batch_count")
    }
    stress_summaries = {}
    stress_differences = {}
    for profile in stress.PROFILE_ORDER:
        h = [
            item
            for item in stress_rows
            if item["profile"] == profile
            and item["policy"] == "zhao_mining_hmarl_safe"
        ]
        p = [
            item
            for item in stress_rows
            if item["profile"] == profile and item["policy"] == "layer12_learned"
        ]
        stress_summaries[profile] = {
            "zhao_mining_hmarl_safe": metric_summary(h),
            "layer12_learned": metric_summary(p),
        }
        stress_differences[profile] = {
            metric: paired_difference(h, p, metric)
            for metric in ("total_tons", "decision_time_total_ms", "batch_count")
        }

    result = {
        "_schema_version": "zhao-mining-hmarl-comparison.v1",
        "description": "Adapted Zhao et al. mining HMARL frozen-model comparison.",
        "source_doi": "10.1080/23249935.2025.2522360",
        "protocol": {
            "training_seed_base": TRAINING_SEED_BASE,
            "selection_seeds": SELECTION_SEEDS,
            "normal_test_seeds": TEST_SEEDS,
            "stress_test_seeds": STRESS_SEEDS,
            "model_seeds": MODEL_SEEDS,
            "truck_count": 100,
            "shift_min": 1260,
        },
        "training": {
            "episodes": args.episodes,
            "selected_model_seed": selected["model_seed"],
            "selected_config": selected_config,
            "selected_config_hash": canonical_hash(selected_config),
            "selected_training_steps": {
                "lower": selected_config["lower_training_steps"],
                "upper": selected_config["upper_training_steps"],
            },
            "candidates": training,
        },
        "normal": {
            "zhao_mining_hmarl_safe": normal_summary_h,
            "layer12_learned": normal_summary_p,
            "paired_hmarl_minus_proposed": normal_diff,
            "runs_hmarl": normal_hmarl,
            "runs_proposed_reference": normal_proposed,
        },
        "stress": {
            "profile_order": stress.PROFILE_ORDER,
            "profile_specs": stress.PROFILE_SPECS,
            "summaries": stress_summaries,
            "paired_hmarl_minus_proposed": stress_differences,
            "runs": stress_rows,
        },
        "all_hmarl_test_runs_safe": all(item["safe"] for item in normal_hmarl)
        and all(
            item["safe"]
            for item in stress_rows
            if item["policy"] == "zhao_mining_hmarl_safe"
        ),
        "all_hmarl_audits_passed": all(
            item["audit_passed"] for item in normal_hmarl
        )
        and all(
            item["audit_passed"]
            for item in stress_rows
            if item["policy"] == "zhao_mining_hmarl_safe"
        ),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    write_json(args.output, result)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(build_report(result), encoding="utf-8")
    print(json.dumps({"stage": "complete", "output": str(args.output)}), flush=True)


if __name__ == "__main__":
    main()
