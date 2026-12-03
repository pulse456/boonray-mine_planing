"""Stage only the sources and model inputs used by the research presets."""
from pathlib import Path
from shutil import copy2

from core import ASSETS, read, sha, write
from traffic_runtime import ROOT

WORKSPACE = Path(__file__).resolve().parent.parent
FILES = {
    'research_dispatch_cycle_20261119': ['cycle.py', 'study.py'],
    'research_narrow_flow_20261119': ['flow.py', 'review_replay.py'],
    'research_return_guard_20261118': ['return_guard.py', 'guard_replay.py', 'batch.py'],
    'research_traffic_tyre_followup_20261118': [
        'traffic_followup.py', 'traffic_event_base.py', 'original_traffic.py', 'frozen_network.py',
        'tyre_replay.py', 'validate_followup.py', 'physical_replay.py',
    ],
    'mine_map_v2_20261019/model': ['mine.json', 'query_joint_shrinkage_100.json'],
    'desktop_app/assets/research/mine_operations_v12_joint_20261021/mixed/model': ['shovel_plans.json'],
}

if __name__ == '__main__':
    expected = read(WORKSPACE/'research_dispatch_cycle_20261119/plan.json')['map_sha256']
    manifest = {}
    for folder, names in FILES.items():
        for name in names:
            source = WORKSPACE / folder / name
            target = ROOT / folder / name
            if folder.startswith('mine_map'):
                assert sha(source) == expected[name]
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(source, target)
            manifest[target.relative_to(ROOT).as_posix()] = sha(source)
    write(ROOT/'manifest.json', manifest)
