"""Archive the minimal frozen donor inputs; never include raw vehicle trajectories."""
from pathlib import Path
from collections import Counter
import gzip,hashlib,json,shutil
W=Path(__file__).resolve().parent;OLD=W.parent/'operations_rebuild_20261014'
def main():
    target=W/'inputs/donor';target.mkdir(exist_ok=True)
    for rel in ['data/slices_30.json','results/query_table_30.json','results/model_30.json']:
        shutil.copy2(OLD/rel,target/Path(rel).name)
    model=json.loads((target/'model_30.json').read_text(encoding='utf-8'));dates=set(model['training_dates']);support=Counter()
    with gzip.open(OLD/'data/task_records.jsonl.gz','rt',encoding='utf-8') as f:
        for line in f:
            task=json.loads(line)
            if not task['valid_for_model'] or task['date'] not in dates:continue
            for key,km in task['hist']['30'].items():
                sid,di=key.rsplit('|',1);support[(sid,di,task['payload_state'])]+=km
    data={'purpose':'frozen_training_support_for_parameter_transfer_not_new_observations','training_dates':sorted(dates),'source_task_records_sha256':hashlib.sha256((OLD/'data/task_records.jsonl.gz').read_bytes()).hexdigest(),'rows':[{'segment_id':s,'direction':di,'payload_state':pa,'distance_km':v} for (s,di,pa),v in sorted(support.items())]}
    (target/'training_support.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.glob('*.json')) if p.name!='manifest.json'}
    (target/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    # Small frozen source snapshots make rebuilding independent of the old checkout.
    legacy_src=W/'inputs/legacy_src';legacy_src.mkdir(exist_ok=True)
    for p in (W.parent/'real_mine_reconstruction/src').glob('*.py'):shutil.copy2(p,legacy_src/p.name)
    legacy_configs=W/'inputs/legacy_configs';legacy_configs.mkdir(exist_ok=True)
    for name in ['layer11_refined_loading_objective.json','layer12_learned_active.json']:shutil.copy2(W.parent/'real_mine_reconstruction/configs'/name,legacy_configs/name)
    app=W/'inputs/legacy_app';app.mkdir(exist_ok=True)
    for name in ['server.py','operations_engine.py','build_thesis.py']:shutil.copy2(OLD/name,app/name)
    shutil.copytree(OLD/'web',app/'web',dirs_exist_ok=True)
    for rel in ['data/extraction_summary.json','results/validation_report.json','results/model_30.json']:
        dest=app/rel;dest.parent.mkdir(exist_ok=True);shutil.copy2(OLD/rel,dest)
    source=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\数据驱动的矿用电动载运装备运营智能决策支持系统研究_七章重构稿_20261014.docx')
    shutil.copy2(source,W/'inputs/thesis_source.docx')
    print(json.dumps({'donor_inputs':len(manifest),'support_rows':len(support),'raw_gps_included':False}))
if __name__=='__main__':main()
