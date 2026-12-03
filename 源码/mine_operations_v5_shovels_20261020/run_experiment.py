"""Frozen, resumable 160-run paired study and baseline engineering checks."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
from collections import Counter
import os,json,time,hashlib,argparse
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v3_20261020'
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf'];ENGINE=None
BASE=dict(truck_count=100,station_count=5,battery_packs_per_station=5,shift_min=1260,energy_factor=1.,executed_energy_factor=1.,charge_reference_soc_pct=0.,charge_reference_minutes=75.,vehicle_mix_dn145=1.)
def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()
def worker(job):
    from operations_engine import hash_payload
    from replay_io import compact,expand,save
    from src.independent_audit import audit_serialized_log
    key=hash_payload({'model_sha256':ENGINE.table_hash,**job})
    out=W/'results/runs'/f'{key}.json';replay=W/'results/replays'/f'{key}.json.gz'
    if out.exists() and replay.exists():
        r=json.loads(out.read_text(encoding='utf8'))
        if r['replay_sha256']==hashlib.sha256(replay.read_bytes()).hexdigest():return r
    r=ENGINE.run(job['policy'],seed=job['seed'],include_log=True,**job['parameters']);log=r.pop('replay_log')
    assert expand(compact(log))==log
    assert audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)==r['audit']
    save(replay,log)
    r.update(replay_file=str(replay.relative_to(W)),replay_sha256=hashlib.sha256(replay.read_bytes()).hexdigest(),lossless_replay_verified=True,independent_replay_rechecked=True)
    out.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    return r
def engineering():
    from operations_engine import OperationsSimulator,legacy
    prior=json.loads((OLD/'results/benchmark_5eaa8f7bc05c.json').read_text(encoding='utf8'))['runs']
    prior={r['parameters']['policy']:r for r in prior if r['parameters']['seed']==20271441 and r['parameters']['energy_factor']==1.}
    ignore={'scenario','run_id','decision_time_total_ms','decision_time_mean_ms','decision_time_p50_ms','decision_time_p95_ms'}
    checks=[]
    for p in POLICIES:
        r=ENGINE.run(p,seed=20271441,shovel_count=10,include_log=True,**BASE)
        normalized=json.loads(json.dumps(r['kpi']))
        diff={k:[v,prior[p]['kpi'].get(k)] for k,v in normalized.items() if k not in ignore and v!=prior[p]['kpi'].get(k)}
        assert not diff,(p,diff)
        checks.append({'kind':'10-shovel archived baseline exact non-timing KPI regression','policy':p,'passed':True,'elapsed_seconds':r['elapsed_seconds']})
        print(json.dumps(checks[-1]),flush=True)
    for n in [15,20]:
        sim=OperationsSimulator('basic',ENGINE.summary,ENGINE.network,seed=20271441,scenario={**BASE,'shovel_count':n},truck_count=100,shift_min=60)
        assigned=Counter(sim.choose_shovel_basic(t).shovel_id for t in sim.trucks.values())
        parent=Counter();material=Counter()
        for t in sim.trucks.values():
            s=sim.choose_shovel_basic(t);parent[s.shovel_id.split('_P2')[0]]+=1;material[s.material]+=1
        assert set(parent.values())=={10} and material=={'coal':40,'spoil':60}
        assert len(sim.shovels)==n and len(assigned)==n
        for s in sim.shovels:
            if '_P2' not in s.shovel_id:continue
            orig=s.shovel_id.split('_P2')[0]
            for f in legacy.RESOURCE_LAYOUT['all_facilities']:
                for payload in ['empty','loaded']:
                    a=ENGINE.network.shortest_route(s.shovel_id,f['id'],'dn145',payload)
                    b=ENGINE.network.shortest_route(orig,f['id'],'dn145',payload)
                    assert (a.distance_m,a.travel_time_min,a.soc_delta_pct)==(b.distance_m,b.travel_time_min,b.soc_delta_pct)
        checks.append({'kind':'workface-preserving assignment and exact parent route equivalence','shovels':n,'assignment_counts':dict(assigned),'material_trucks':dict(material),'passed':True})
        print(json.dumps(checks[-1]),flush=True)
    (W/'results/engineering.json').write_text(json.dumps({'checks':checks,'passed':True,'model_sha256':ENGINE.table_hash},indent=2),encoding='utf8')
def main():
    p=argparse.ArgumentParser();p.add_argument('--engineering',action='store_true');p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    for d in ['runs','replays']:(W/'results'/d).mkdir(exist_ok=True)
    init()
    if a.engineering:return engineering()
    assert json.loads((W/'results/engineering.json').read_text())['model_sha256']==ENGINE.table_hash
    jobs=[{'policy':p,'seed':s,'parameters':{**BASE,'shovel_count':n}} for s in range(20271441,20271461) for n in [15,20] for p in POLICIES]
    design={'model_sha256':ENGINE.table_hash,'jobs':jobs,'paired_seeds':list(range(20271441,20271461)),'new_runs':160,'reuse_baseline_runs':80,'new_training':False,'new_calibration':False,'unmodified_road_parameters':True,'baseline':'first mixed coal and spoil V3','shovel_placement_file':'model/shovel_plans.json'}
    target=W/'results/manifest.json'
    if target.exists():assert json.loads(target.read_text(encoding='utf8'))==design
    else:target.write_text(json.dumps(design,ensure_ascii=False,indent=2),encoding='utf8')
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init) as pool:
        for fut in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(fut.result());progress={'done':len(rows),'total':160,'complete_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_seconds':round(time.time()-began,1)}
            (W/'results/progress.json').write_text(json.dumps(progress),encoding='utf8')
            if len(rows)%8==0:print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['parameters']['shovel_count'],r['parameters']['policy'],r['parameters']['seed']))
    (W/'results/completed.json').write_text(json.dumps({'design':design,'runs':rows,'elapsed_seconds':time.time()-began},ensure_ascii=False,separators=(',',':')),encoding='utf8')
if __name__=='__main__':main()
