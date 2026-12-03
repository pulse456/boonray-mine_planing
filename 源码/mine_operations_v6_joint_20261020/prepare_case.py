"""Isolate joint resource sizing and an explicitly adapted RH-ALNS comparator."""
from pathlib import Path
import json,hashlib,shutil
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v5_shovels_20261020'
def main():
    if (W/'model/mine.json').exists():raise RuntimeError('Never overwrite a prepared version')
    for d in ['model','inputs','results','qa','delivery']:(W/d).mkdir(exist_ok=True)
    shutil.copytree(OLD/'runtime',W/'runtime',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for f in ['operations_engine.py','charging.py','charging_simulator.py','replay_io.py']:shutil.copy2(OLD/f,W/f)
    for f in ['query_joint_shrinkage_100.json','scenario_defaults.json','roads.geojson','shovel_plans.json']:shutil.copy2(OLD/'model'/f,W/'model'/f)
    shutil.copy2(OLD/'inputs/task_type_summary.json',W/'inputs/task_type_summary.json')
    mine=json.loads((OLD/'model/mine.json').read_text(encoding='utf8'));stations=[f for f in mine['facilities'] if f['type']=='swap_station']
    for f in stations:
        clone={**f,'id':f['id']+'_P2','label':f['label']+' parallel 2','name':f['name']+' parallel 2','parent_station_id':f['id'],'parameter_source':'co-located additional station with independent bay and turnover inventory'}
        mine['facilities'].append(clone)
    mine['metadata']['joint_capacity_version']='operations-v6-20261020'
    (W/'model/mine.json').write_text(json.dumps(mine,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    paths=[*sorted((OLD/'runtime/src').glob('*.py')),*sorted((OLD/'runtime/configs').glob('*.json')),OLD/'operations_engine.py',OLD/'charging.py',OLD/'charging_simulator.py',OLD/'model/mine.json',OLD/'model/shovel_plans.json',OLD/'model/query_joint_shrinkage_100.json',OLD/'results/completed.json']
    (W/'inputs/preservation.json').write_text(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},indent=2),encoding='utf8')
    config={'schema':'rh-alns-adaptation.v1','source_doi':'10.1080/00207543.2026.2644566','source_year':2026,'source_title':'Battery-aware integrated scheduling of open-pit electric mining trucks: MIP model and three-stage adaptive large neighbourhood search','scope':'engineering adaptation, not a reproduction of the paper objective, encoding, operators or full algorithm','horizon_min':120.,'max_chain_actions':2,'iterations_per_batch':8,'destroy_fraction':.25,'destroy_max':3,'reaction':.2,'segment_batches':40,'initial_temperature':4.,'cooling':.85,'reward_weights':[5.,2.,1.,0.],'first_ton_reward':1.,'second_ton_reward':.5,'duration_weight':.3,'queue_weight':.25,'soc_weight':.1,'operator_names':{'destroy':['random','high_cost','same_workface'],'repair':['greedy','regret2']},'batch_window_min':.05,'forecast':'committed resource availability and planned energy only; conservative loading duration; no future realized draws; no task sequence committed beyond current action'}
    (W/'runtime/configs/rh_alns.json').write_text(json.dumps(config,indent=2),encoding='utf8')
    design={'schema':'joint-utilization-design.v1','targets':[70,80],'utilization_definition':'sum of in-shift loading service minutes divided by active shovel count and 1260 min; all active shovels included','target_rule':'mean >= target; also report lower CI and seed attainment; no requirement that every shovel reaches target','selection':'reference fixed MCF screening only, common frozen configurations for five-policy comparisons; per-policy target-qualified economics reported separately','screen_seeds':list(range(20291001,20291006)),'confirmation_seeds':list(range(20301001,20301021)),'base_candidates':{'10':[100,120,140],'15':[130,150,180],'20':[160,200,240]},'supplement_rule':'only if resource bottleneck evidence, compare B=8 then10 at same W=5; if bay bottleneck add W=6 then8 co-located independent stations; no road/energy recalibration','bottleneck_trigger':'peak charging utilization >=85% or mean swap queue per completion >=3 min; peak bay utilization >=85%; return failures alone do not prove resource bottleneck','screen_extend_rule':'if no target-feasible reference case, extend fleet by20 up to300 and/or triggered replenishment ladder; do not alter policies','max_formal_selected_configs':6,'frozen_baselines':True,'fees':{'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'turnover_slot_hour':2,'swap_event':20},'new_health_models':False}
    (W/'inputs/design.json').write_text(json.dumps(design,indent=2),encoding='utf8')
    print(str(W))
if __name__=='__main__':main()
