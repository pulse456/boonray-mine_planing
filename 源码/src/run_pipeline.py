"""Generate scenario JSON and run mine simulations.

Usage:
    py -m src.run_pipeline
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config, save_config
from .mine_model import generate_scenario
from .simulator import MineSimulator


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_pipeline(config_path: str | Path = "data/simulation_config.json", out: str | Path = "data", policy: str = "both") -> dict:
    out_dir = Path(out)
    config = load_config(config_path)
    save_config(config, config_path)
    scenario = generate_scenario(config)
    write_json(out_dir / "scenario.json", scenario)

    sample_interval = int(config["output"].get("sample_interval_min", 5))
    max_extra_return = int(config["output"].get("max_extra_return_min", 600))
    policies = ["basic", "smart"] if policy == "both" else [policy]
    results = {}
    for item in policies:
        sim = MineSimulator(scenario, policy=item, sample_interval_min=sample_interval)
        result = sim.run(max_extra_return_min=max_extra_return)
        write_json(out_dir / f"simulation_{item}.json", result)
        results[item] = result
        print(
            f"{item}: total={result['kpi']['total_tons']:.0f}t, "
            f"coal={result['kpi']['coal_tons']:.0f}t, spoil={result['kpi']['spoil_tons']:.0f}t, "
            f"returned={result['kpi']['returned_to_depot']}/{result['kpi']['truck_count']}"
        )
    return {"config": config, "scenario": scenario, "results": results}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data", help="Output directory for JSON files")
    parser.add_argument("--config", default="data/simulation_config.json", help="Simulation config JSON")
    parser.add_argument("--policy", choices=["basic", "smart", "both"], default="both")
    args = parser.parse_args()
    run_pipeline(args.config, args.out, args.policy)


if __name__ == "__main__":
    main()
