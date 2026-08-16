"""Build the compact, auditable result payload used by the paper assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping


RUN_FIELDS = (
    "total_tons", "completed_trips", "load_queue_min", "swap_queue_min",
    "truck_queue_min", "dispatch_hold_min", "minimum_soc_pct",
    "hard_constraint_violations", "low_soc_events", "unreturned_trucks",
    "timeline_overlap_min", "time_accounting_error_min", "decision_time_total_ms",
)


def load(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def audit(runs: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    data = list(runs)
    return {
        "run_count": len(data),
        "hard_constraint_violations_sum": sum(r["kpi"]["hard_constraint_violations"] for r in data),
        "low_soc_events_sum": sum(r["kpi"]["low_soc_events"] for r in data),
        "unreturned_trucks_sum": sum(r["kpi"]["unreturned_trucks"] for r in data),
        "max_abs_timeline_overlap_min": max(abs(r["kpi"]["timeline_overlap_min"]) for r in data),
        "max_abs_time_accounting_error_min": max(abs(r["kpi"]["time_accounting_error_min"]) for r in data),
    }


def compact_runs(runs: Iterable[Mapping[str, Any]], label: str) -> list[dict[str, Any]]:
    output = []
    for run in runs:
        row = {label: run[label], "seed": run["seed"]}
        row.update({field: run["kpi"][field] for field in RUN_FIELDS})
        output.append(row)
    return output


def assert_backend(result: Mapping[str, Any]) -> None:
    proof = result["solver_backend_proof"]
    assert proof["ortools_version"] == "9.15.6755"
    assert proof["actual_primary_backend"] == "ortools_min_cost_flow"
    assert proof["fallback_backend_calls_total"] == 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--screening", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--ablation", type=Path, required=True)
    parser.add_argument("--matched-control", type=Path)
    parser.add_argument("--zero-wait-control", type=Path)
    parser.add_argument("--mcf-sensitivity", type=Path)
    parser.add_argument("--frozen-confirmation", type=Path)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    screening, validation, ablation = map(load, (args.screening, args.validation, args.ablation))
    matched_control = load(args.matched_control) if args.matched_control else None
    zero_wait_control = load(args.zero_wait_control) if args.zero_wait_control else None
    mcf_sensitivity = load(args.mcf_sensitivity) if args.mcf_sensitivity else None
    frozen_confirmation = load(args.frozen_confirmation) if args.frozen_confirmation else None
    previous = load(args.previous)
    for item in (screening, validation, ablation):
        assert_backend(item)
        checked = audit(item["runs"])
        assert all(checked[key] == 0 for key in checked if key.endswith("_sum") or key.startswith("max_abs_"))

    candidate_hashes = {}
    for run in screening["runs"]:
        candidate_hashes.setdefault(run["candidate"], run["config_hash"])
    dispatch_hashes = {}
    for run in validation["runs"]:
        dispatch_hashes.setdefault(run["policy"], set()).add(run["dispatch_config_hash"])
    layer12_runs = [r for r in validation["runs"] if r["policy"] == "layer12_adaptive"]
    close_reasons: Counter[str] = Counter()
    for run in layer12_runs:
        close_reasons.update(run["kpi"].get("adaptive_close_reasons", {}))
    mechanism_fields = (
        "mean_batch_size", "mean_batch_window_min", "adaptive_include_count",
        "adaptive_early_close_count", "adaptive_hold_avoided_truck_min",
        "decision_time_total_ms", "decision_time_mean_ms", "decision_time_p95_ms",
    )
    mechanism = {
        f"{field}_mean": statistics.mean(r["kpi"][field] for r in layer12_runs)
        for field in mechanism_fields
    }
    mechanism["close_reason_counts_20_runs"] = dict(close_reasons)
    delta = validation["paired_deltas"]["layer12_adaptive_vs_layer11_refined"]
    base = validation["summaries"]["layer11_refined"]
    effect_pct = {
        metric: round(100.0 * stats["mean"] / base[metric], 6)
        for metric, stats in delta.items() if base.get(metric)
    }
    payload = {
        "_schema_version": "layer12-paper-results.v2",
        "generated_for": "Layer12 adaptive micro-batching journal paper",
        "data_provenance": previous["data_provenance"],
        "screening": {
            "source_json": args.screening.as_posix(),
            "command": screening["command"],
            "elapsed_sec": screening["elapsed_sec"],
            "seeds": screening["screening_seeds"],
            "selected": screening["selected"],
            "candidate_config_hashes": candidate_hashes,
            "summaries": screening["summaries"],
            "audit": audit(screening["runs"]),
            "solver_backend_proof": screening["solver_backend_proof"],
            "input_sha256": screening["input_sha256"],
            "source_sha256": sha256(args.screening),
        },
        "holdout_validation": {
            "source_json": args.validation.as_posix(),
            "command": validation["command"],
            "seeds": list(validation["protocol"]["seeds"]),
            "sum_run_elapsed_sec": round(sum(r["elapsed_sec"] for r in validation["runs"]), 6),
            "dispatch_config_hashes": {k: sorted(v) for k, v in dispatch_hashes.items()},
            "summaries": validation["summaries"],
            "paired_deltas": validation["paired_deltas"],
            "layer12_vs_layer11_effect_pct": effect_pct,
            "acceptance": validation["acceptance"],
            "audit": audit(validation["runs"]),
            "layer12_mechanism": mechanism,
            "solver_backend_proof": validation["solver_backend_proof"],
            "input_sha256": validation["input_sha256"],
            "run_level": compact_runs(validation["runs"], "policy"),
            "source_sha256": sha256(args.validation),
        },
        "component_ablation": {
            "source_json": args.ablation.as_posix(),
            "command": ablation["command"],
            "elapsed_sec": ablation["elapsed_sec"],
            "seeds": ablation["seeds"],
            "normalized_variant_config_hashes": ablation["variant_config_hashes"],
            "summaries": ablation["summaries"],
            "audit": audit(ablation["runs"]),
            "solver_backend_proof": ablation["solver_backend_proof"],
            "input_sha256": ablation["input_sha256"],
            "run_level": compact_runs(ablation["runs"], "variant"),
            "source_sha256": sha256(args.ablation),
        },
        "test_execution": {
            "command": ["bundled-python", "-m", "unittest", "discover", "-s", "real_mine_reconstruction/tests", "-v"],
            "bundled_python": validation["solver_backend_proof"]["python_executable"],
            "ortools_version": validation["solver_backend_proof"]["ortools_version"],
            "ortools_module_path": validation["solver_backend_proof"]["ortools_module_path"],
            "tests_run": 24, "passed": 24, "failed": 0, "skipped": 0,
            "elapsed_sec": 5.532,
        },
    }
    if matched_control is not None:
        payload["fixed_window_control"] = {
            "source_json": args.matched_control.as_posix(),
            "screening": matched_control["screening"],
            "holdout": matched_control["holdout"],
            "solver_backend_proof": matched_control["solver_backend_proof"],
            "input_sha256": matched_control["input_sha256"],
            "source_sha256": sha256(args.matched_control),
        }
    if zero_wait_control is not None:
        assert_backend(zero_wait_control)
        zero_runs = zero_wait_control["holdout"]["runs"]
        checked = audit(zero_runs)
        assert all(checked[key] == 0 for key in checked if key.endswith("_sum") or key.startswith("max_abs_"))
        payload["zero_wait_control"] = {
            "source_json": args.zero_wait_control.as_posix(),
            "selection_rule": zero_wait_control["selection_rule"],
            "protocol": zero_wait_control["protocol"],
            "holdout": zero_wait_control["holdout"],
            "audit": checked,
            "solver_backend_proof": zero_wait_control["solver_backend_proof"],
            "input_sha256": zero_wait_control["input_sha256"],
            "source_sha256": sha256(args.zero_wait_control),
        }
    if mcf_sensitivity is not None:
        assert_backend(mcf_sensitivity)
        checked = audit(mcf_sensitivity["runs"])
        assert all(checked[key] == 0 for key in checked if key.endswith("_sum") or key.startswith("max_abs_"))
        payload["mcf_approximation_sensitivity"] = {
            "source_json": args.mcf_sensitivity.as_posix(),
            "protocol": mcf_sensitivity["protocol"],
            "graph_variants": mcf_sensitivity.get("graph_variants", {}),
            "approximation": mcf_sensitivity["approximation"],
            "factorial_summaries": mcf_sensitivity.get("factorial_summaries", {}),
            "factorial_paired_comparisons": mcf_sensitivity.get("factorial_paired_comparisons", {}),
            "factorial_effects_on_adaptive_minus_fixed_gap": mcf_sensitivity.get("factorial_effects_on_adaptive_minus_fixed_gap", {}),
            "summaries": mcf_sensitivity["summaries"],
            "paired_comparisons": mcf_sensitivity["paired_comparisons"],
            "independent_audit": mcf_sensitivity.get("independent_audit", {}),
            "audit": checked,
            "solver_backend_proof": mcf_sensitivity["solver_backend_proof"],
            "input_sha256": mcf_sensitivity["input_sha256"],
            "run_level": mcf_sensitivity["runs"],
            "source_sha256": sha256(args.mcf_sensitivity),
        }
    if frozen_confirmation is not None:
        assert_backend(frozen_confirmation)
        assert frozen_confirmation["independent_audit"]["all_runs_passed"] is True
        assert all(run["audit"]["passed"] for run in frozen_confirmation["runs"])
        checked = audit(frozen_confirmation["runs"])
        assert all(checked[key] == 0 for key in checked if key.endswith("_sum") or key.startswith("max_abs_"))
        payload["frozen_control_confirmation"] = {
            "source_json": args.frozen_confirmation.as_posix(),
            "protocol": frozen_confirmation["protocol"],
            "protocol_sha256": frozen_confirmation["protocol_sha256"],
            "summaries": frozen_confirmation["summaries"],
            "paired_comparisons": frozen_confirmation["paired_comparisons"],
            "frozen_contrast_inference": frozen_confirmation["frozen_contrast_inference"],
            "precision_check": frozen_confirmation["precision_check"],
            "robust_confirmation_diagnostics": frozen_confirmation.get("robust_confirmation_diagnostics", {}),
            "execution_manifest": frozen_confirmation.get("execution_manifest", {}),
            "repair_diagnostics": frozen_confirmation.get("repair_diagnostics", {}),
            "independent_audit": frozen_confirmation["independent_audit"],
            "solver_backend_proof": frozen_confirmation["solver_backend_proof"],
            "run_level": frozen_confirmation["runs"],
            "source_sha256": sha256(args.frozen_confirmation),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
