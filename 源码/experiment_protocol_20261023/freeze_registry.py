"""Freeze archived comparison records; never imports or runs a simulator."""
from pathlib import Path
import hashlib
import json

HERE = Path(__file__).resolve().parent
THESIS = Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文')
SEEDS = list(range(20885001, 20885021))
SPEC = {
    'joint_noise_version': 'joint-routine.v1',
    'execution_travel_fraction': .10, 'forecast_travel_fraction': .05,
    'energy_forecast_fraction': .10, 'loading_time_variation_pct': .10,
    'unloading_time_variation_pct': .10, 'swap_time_variation_pct': .10,
    'travel_field_bucket_min': 5., 'soc_observation_error_pct': 0.,
    'charging_time_variation_pct': 0., 'risk_events': [],
}
RESOURCES = dict(truck_count=100, shovel_count=10, station_count=5,
                 battery_packs_per_station=5, shift_min=1260)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for part in iter(lambda: f.read(4*1024*1024), b''): h.update(part)
    return h.hexdigest()

def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def validate_rows(rows, case, labels):
    keys=set()
    for row in rows:
        p=row['parameters']; key=(row.get('label'), p['seed'])
        assert key not in keys, ('duplicate',case,key)
        keys.add(key)
        assert row['case']==case
        assert row['joint_noise_spec']==SPEC, ('noise mismatch',case,key)
        assert all(p[k]==v for k,v in RESOURCES.items()), ('resource mismatch',case,key)
        assert all(row['kpi']['scenario'].get(k)==v for k,v in SPEC.items())
    assert keys=={(label,seed) for label in labels for seed in SEEDS}, ('seed coverage',case)

def main():
    if (HERE/'protocol.json').exists():
        protected=read(HERE/'protected_files.json')
        for path,expected in protected.items():
            assert sha(path)==expected, ('frozen source changed',path)
        print(json.dumps(dict(status='already_frozen_verified_only',protected_files=len(protected))))
        return
    archive=THESIS/'六策略独立元启发式比较_20261021/实验归档'
    sources=[]; entries=[]; protected={}
    for case in ['mixed','spoil']:
        path=archive/'formal'/f'{case}.json'
        rows=read(path)['runs']
        labels=['basic','fixed_1min','ss_ambc_b','alns','ga','vns']
        validate_rows(rows,case,labels)
        protected[str(path)]=sha(path)
        sources.append(dict(case=case,version='v16',path=str(path),sha256=sha(path)))
        for r in rows:
            replay=archive/r['replay_file']
            assert replay.is_file(), replay
            assert sha(replay)==r['replay_sha256'], replay
            protected[str(replay)]=r['replay_sha256']
            entries.append(dict(case=case,method=r['label'],version='v16',seed=r['parameters']['seed'],
                source=str(path),source_sha256=sha(path),replay=str(replay),replay_sha256=r['replay_sha256'],
                parameters_sha256=r['parameters_sha256'],model_sha256=r['model_sha256'],
                parent_model_sha256=r['parent_model_sha256'],audit=r['audit'],
                primary_comparator=r['label'] in ['alns','ga','fixed_1min'],kpi=r['kpi']))
        selection=archive/'formal_selection'/f'{case}.json'
        protected[str(selection)]=sha(selection)
        selected=read(selection)['selected']
        for method in ['alns','ga','vns']:
            assert selected[method]['config']['evaluation_budget']==512, (case,method,selected[method]['config'])
    protocol=dict(schema='comparison-protocol.v1',frozen_on='2026-10-23',
        paired_seeds=SEEDS,exploration_seeds=list(range(20883001,20883004)),
        validation_seeds=list(range(20884001,20884006)),cases=['mixed','spoil'],resources=RESOURCES,
        joint_noise_spec=SPEC,primary_comparators=['alns','ga','fixed_1min'],
        baseline_action='archive_only_never_automatic_rerun',new_method_runs_only=True,
        test_set_status='previously_viewed_reused_comparison_not_new_confirmation',
        incompatible_environment_action='stop_and_request_user_direction',
        tune_on_paired_seeds=False,search_evaluation_budget=512,
        source_archives=sources)
    write(HERE/'protocol.json',protocol)
    write(HERE/'baseline_registry.json',dict(schema='baseline-registry.v1',entries=entries))
    write(HERE/'protected_files.json',protected)
    print(json.dumps(dict(rows=len(entries),protected_files=len(protected),seeds=[SEEDS[0],SEEDS[-1]])))

if __name__=='__main__': main()
