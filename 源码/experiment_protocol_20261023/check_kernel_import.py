"""Load retained model/code and compare its identity; never call run()."""
from pathlib import Path
import argparse
import importlib.util
import json
import sys

p=argparse.ArgumentParser();p.add_argument('--case',choices=['mixed','spoil'],required=True);a=p.parse_args()
physical=Path('D:/boonray_codex_worktrees/5931/boonray')
spec=importlib.util.spec_from_file_location('preserve_frozen_paths','D:/boonray_migration_20261021/resume_v20.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
parent=physical/'mine_operations_v12_joint_20261021'
sys.path[:0]=[str(parent/a.case),str(parent)]
from joint_engine import OperatingEngine
engine=OperatingEngine()
registry=json.loads((physical/'experiment_protocol_20261023/baseline_registry.json').read_text(encoding='utf-8'))
expected={r['parent_model_sha256'] for r in registry['entries'] if r['case']==a.case}
assert expected=={engine.table_hash},(a.case,expected,engine.table_hash)
out=dict(case=a.case,model_sha256=engine.table_hash,archived_identity_matches=True,simulation_runs=0)
(physical/f'experiment_protocol_20261023/kernel_check_{a.case}.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(out))
