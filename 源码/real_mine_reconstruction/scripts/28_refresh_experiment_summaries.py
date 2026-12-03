"""Rebuild experiment summaries and reports without rerunning simulations."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_support import paired_delta, summarize_policy
from src.stream_json import load_json, write_json


def load_script(filename: str, name: str):
    path = TASK_ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def refresh_robustness() -> None:
    path = TASK_ROOT / "outputs" / "robustness_analysis.json"
    result = load_json(path)
    by_policy = {
        name: [item for item in result["runs"] if item["policy"] == name]
        for name in result["labels"]
    }
    result["summaries"] = {name: summarize_policy(items) for name, items in by_policy.items()}
    result["paired_deltas_vs_rolling"] = {
        name: paired_delta(items, by_policy["rolling"])
        for name, items in by_policy.items()
        if name not in {"basic", "rolling"}
    }
    result["metadata"]["ci_method"] = "paired Student-t 95% confidence interval"
    write_json(path, result)
    load_script("26_run_robustness_analysis.py", "refresh_robustness_report").write_report(result)


def refresh_ablation() -> None:
    path = TASK_ROOT / "outputs" / "layer11_policy_ablation.json"
    result = load_json(path)
    by_ablation = {
        name: [item for item in result["runs"] if item["ablation"] == name]
        for name in result["labels"]
    }
    result["summaries"] = {name: summarize_policy(items) for name, items in by_ablation.items()}
    result["paired_deltas_vs_full"] = {
        name: paired_delta(items, by_ablation["full"])
        for name, items in by_ablation.items()
        if name != "full"
    }
    result["metadata"]["ci_method"] = "paired Student-t 95% confidence interval"
    write_json(path, result)
    load_script("27_run_policy_ablation_study.py", "refresh_ablation_report").write_report(result)


def main() -> None:
    refresh_robustness()
    refresh_ablation()
    refinement_path = TASK_ROOT / "outputs" / "loading_assignment_weight_refinement.json"
    if refinement_path.exists():
        refinement = load_json(refinement_path)
        load_script("29_refine_loading_assignment_weights.py", "refresh_refinement_report").write_report(refinement)
    print("Refreshed robustness and ablation summaries with paired Student-t confidence intervals.")


if __name__ == "__main__":
    main()
