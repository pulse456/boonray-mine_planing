"""Compatibility entry point for the real-road policy comparison."""

from __future__ import annotations

import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.simulator import *  # noqa: F401,F403
from src.simulator import main


if __name__ == "__main__":
    main()
