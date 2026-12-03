"""Copy frozen inputs/runtime only; never overwrite a previous release."""
from pathlib import Path
import shutil

W = Path(__file__).resolve().parent
SOURCE = W.parent / 'mine_operations_v10_confirm_20261021'
for case in ('mixed', 'spoil'):
    target = W / case
    target.mkdir(parents=True, exist_ok=True)
    for name in ('runtime', 'model', 'inputs', 'configs'):
        if not (target / name).exists():
            shutil.copytree(SOURCE / case / name, target / name,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('operations_engine.py', 'charging.py', 'charging_simulator.py',
                 'causal_simulator.py', 'causal_dispatch.py', 'replay_io.py'):
        dst = target / ('frozen_engine.py' if name == 'operations_engine.py' else name)
        if not dst.exists():
            shutil.copy2(SOURCE / case / name, dst)
    dst = target / 'training_agent_source.py'
    if not dst.exists():
        shutil.copy2(W.parent / 'mine_operations_v7_ssambc_20261020/training_agent_source.py', dst)
print('Copied frozen two-case inputs without changing source release.', flush=True)
