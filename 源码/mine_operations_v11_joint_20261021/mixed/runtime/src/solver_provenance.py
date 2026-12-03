"""Fail-closed OR-Tools verification and backend-call provenance."""

from __future__ import annotations

import hashlib
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import src.centralized_dispatcher as dispatcher_module
from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def portable_path(path: Path) -> str:
    """Return a repository-relative provenance path without host identity."""
    resolved = path.resolve()
    repository_root = Path(__file__).resolve().parents[2]
    try:
        return resolved.relative_to(repository_root).as_posix()
    except ValueError:
        return resolved.name


def instrument_and_verify_ortools(calls: Counter[str]) -> dict[str, Any]:
    """Require OR-Tools and instrument every assignment backend method."""
    if dispatcher_module.ortools_min_cost_flow is None:
        raise RuntimeError(
            "OR-Tools min-cost-flow is unavailable. Set PYTHONPATH to the "
            "configured Python 3.12 site-packages directory."
        )
    import ortools

    backend_methods = {
        "ortools_min_cost_flow": "clear_batch_ortools_min_cost_flow",
        "scipy_hungarian_fallback": "clear_batch_scipy_hungarian",
        "internal_min_cost_flow_fallback": "clear_batch_min_cost_flow",
        "internal_hungarian_fallback": "clear_batch_hungarian",
    }
    for label, method_name in backend_methods.items():
        original = getattr(CentralizedMinCostFlowDispatcher, method_name)

        def counted(self, *args, __label=label, __original=original, **kwargs):
            calls[__label] += 1
            return __original(self, *args, **kwargs)

        setattr(CentralizedMinCostFlowDispatcher, method_name, counted)

    return {
        "required_backend": "ortools_min_cost_flow",
        "ortools_version": ortools.__version__,
        "ortools_module_path": "ortools/__init__.py",
        "dispatcher_ortools_import_available": True,
        "python_executable": Path(sys.executable).name,
        "python_version": sys.version,
    }


def backend_proof(
    base: dict[str, Any], calls: Counter[str]
) -> dict[str, Any]:
    primary_calls = calls["ortools_min_cost_flow"]
    fallback_calls = sum(
        count for label, count in calls.items() if label != "ortools_min_cost_flow"
    )
    if primary_calls <= 0:
        raise RuntimeError("No OR-Tools min-cost-flow calls were observed.")
    if fallback_calls:
        raise RuntimeError(
            f"Observed {fallback_calls} fallback backend calls; refusing result."
        )
    return {
        **base,
        "backend_method_call_counts": dict(calls),
        "actual_primary_backend": "ortools_min_cost_flow",
        "fallback_backend_calls_total": fallback_calls,
    }
