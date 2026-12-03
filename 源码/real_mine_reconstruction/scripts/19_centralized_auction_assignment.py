"""Compatibility entry point for centralized vehicle/task assignment."""

from __future__ import annotations

import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import *  # noqa: F401,F403
from src.centralized_dispatcher import main


if __name__ == "__main__":
    main()
