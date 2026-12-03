"""Re-audit HMARL results with alternative-route-aware replay."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any


TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, ScenarioConfig  # noqa: E402
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import write_json  # noqa: E402


def load_module(filename: str, name: str):
    path = TASK_ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def worker(payload: tuple[str, int, int, dict[str, Any]]) -> dict[str, Any]:
    profile, replicate, seed, config = payload
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    import torch

    torch.set_num_threads(1)
    if profile == "normal":
        scenario = ScenarioConfig()
    else:
        stress = load_module("42_run_random_event_stress_test.py", "stress42_reaudit")
        scenario = stress.generate_risk_scenario(
            profile, replicate=replicate, seed=seed, truck_count=100
        )
    runner = ExperimentRunner(TASK_ROOT)
    output = runner.run(
        "zhao_mining_hmarl_safe",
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
    return {
        "profile": profile,
        "seed": seed,
        "total_tons": output["kpi"]["total_tons"],
        "audit_passed": bool(audit["passed"]),
        "audit_violation_count": audit["violation_count"],
        "audit_margins": audit["margins"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument(
        "--result",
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
    result = json.loads(args.result.read_text(encoding="utf-8"))
    config = result["training"]["selected_config"]
    jobs = [
        ("normal", index, seed, config)
        for index, seed in enumerate(result["protocol"]["normal_test_seeds"], 1)
    ]
    jobs.extend(
        (profile, index, seed, config)
        for profile in result["stress"]["profile_order"]
        for index, seed in enumerate(result["protocol"]["stress_test_seeds"], 1)
    )
    audits = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(worker, item) for item in jobs]
        for index, future in enumerate(as_completed(futures), 1):
            audits.append(future.result())
            if index % 10 == 0:
                print(json.dumps({"stage": "reaudit", "completed": index}), flush=True)
    lookup = {(item["profile"], item["seed"]): item for item in audits}
    deterministic = True
    for row in result["normal"]["runs_hmarl"]:
        audit = lookup[("normal", row["seed"])]
        deterministic &= float(row["kpi"]["total_tons"]) == float(audit["total_tons"])
        row.update(
            {
                "audit_passed": audit["audit_passed"],
                "audit_violation_count": audit["audit_violation_count"],
                "audit_margins": audit["audit_margins"],
            }
        )
    for row in result["stress"]["runs"]:
        if row["policy"] != "zhao_mining_hmarl_safe":
            continue
        audit = lookup[(row["profile"], row["seed"])]
        deterministic &= float(row["kpi"]["total_tons"]) == float(audit["total_tons"])
        row.update(
            {
                "audit_passed": audit["audit_passed"],
                "audit_violation_count": audit["audit_violation_count"],
                "audit_margins": audit["audit_margins"],
            }
        )
    result["normal"]["zhao_mining_hmarl_safe"]["audit_pass_rate"] = sum(
        item["audit_passed"] for item in result["normal"]["runs_hmarl"]
    ) / len(result["normal"]["runs_hmarl"])
    for profile in result["stress"]["profile_order"]:
        rows = [
            item
            for item in result["stress"]["runs"]
            if item["policy"] == "zhao_mining_hmarl_safe"
            and item["profile"] == profile
        ]
        result["stress"]["summaries"][profile]["zhao_mining_hmarl_safe"][
            "audit_pass_rate"
        ] = sum(item["audit_passed"] for item in rows) / len(rows)
    result["all_hmarl_audits_passed"] = all(
        item["audit_passed"] for item in audits
    )
    result["reaudit"] = {
        "alternative_route_aware": True,
        "run_count": len(audits),
        "all_rerun_tonnages_identical": deterministic,
        "all_audits_passed": result["all_hmarl_audits_passed"],
        "runs": sorted(audits, key=lambda item: (item["profile"], item["seed"])),
    }
    if not deterministic:
        raise RuntimeError("re-audit run changed a stored tonnage")
    write_json(args.result, result)
    compare = load_module("60_compare_zhao_mining_hmarl_sota.py", "hmarl60_report")
    args.report.write_text(compare.build_report(result), encoding="utf-8")
    print(
        json.dumps(
            {
                "stage": "complete",
                "all_audits_passed": result["all_hmarl_audits_passed"],
                "deterministic": deterministic,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
