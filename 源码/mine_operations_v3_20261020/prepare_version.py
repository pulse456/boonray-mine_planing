"""Copy frozen v2 dependencies into an isolated v3, without changing archives."""
from pathlib import Path
import hashlib,json,shutil
W=Path(__file__).resolve().parent
OLD=W.parent/'mine_map_v2_20261019'
def main():
    if (W/'charging_simulator.py').exists():raise SystemExit('V3 already implemented; initialization would overwrite it and is intentionally blocked')
    for folder in ['model','runtime','web','data']:
        shutil.copytree(OLD/folder,W/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    (W/'inputs').mkdir(exist_ok=True)
    for name in ['task_type_summary.json']:
        shutil.copy2(OLD/'inputs'/name,W/'inputs'/name)
    for name in ['operations_engine.py','network.py','replay_io.py','server.py']:
        shutil.copy2(OLD/name,W/name)
    legacy=W.parent/'real_mine_reconstruction'
    shutil.copy2(legacy/'src/hrl_sota_dispatcher.py',W/'runtime/src/hrl_sota_dispatcher.py')
    shutil.copy2(legacy/'configs/zhao_hrl_d3qn_mcf.json',W/'runtime/configs/zhao_hrl_d3qn_mcf.json')
    for folder in ['results/runs','results/replays','tests','delivery']:(W/folder).mkdir(parents=True,exist_ok=True)
    original={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [OLD/'operations_engine.py',OLD/'runtime/src/simulator.py',OLD/'runtime/src/centralized_dispatcher.py',OLD/'runtime/src/independent_audit.py',OLD/'results/operating_experiments.json',OLD/'model/scenario_defaults.json']}
    (W/'inputs/v2_preservation_manifest.json').write_text(json.dumps(original,ensure_ascii=False,indent=2),encoding='utf-8')
    print('isolated v3 initialized')
if __name__=='__main__':main()
