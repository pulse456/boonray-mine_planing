"""Lossless compact delivery archive and fresh independent replay, no new simulation."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
import argparse,gzip,hashlib,json,os,time
from operations_engine import OperatingEngine
from src.independent_audit import audit_serialized_log
from replay_io import compact,expand,load,save
W=Path(__file__).resolve().parent;ENGINES={}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def work(p):
    p=Path(p)
    for attempt in range(10):
        try:r=json.loads(p.read_text(encoding='utf-8'));break
        except json.JSONDecodeError:
            if attempt==9:raise
            time.sleep(.05)
    root=W/'portable_case';target=root/r['replay_file'];out=root/'results/runs'/p.name
    original=W/r['replay_file']
    if out.exists() and target.exists():
        prev=json.loads(out.read_text(encoding='utf-8'))
        if prev.get('original_full_replay_sha256')==r['replay_sha256'] and prev.get('replay_sha256')==sha(target):return {'name':p.name,'passed':True,'full_bytes':original.stat().st_size,'compact_bytes':target.stat().st_size,'reused':True}
    assert sha(original)==r['replay_sha256']
    with gzip.open(original,'rt',encoding='utf-8') as f:log=json.load(f)
    packed=compact(log);assert expand(packed)==log
    target.parent.mkdir(parents=True,exist_ok=True)
    with gzip.open(target,'wt',encoding='utf-8',compresslevel=6) as f:json.dump(packed,f,ensure_ascii=False,separators=(',',':'))
    restored=load(target);assert restored==log
    variant=r['scenario_id'].removeprefix('energy_input_') if r['scenario_id'].startswith('energy_input_') else 'joint_shrinkage_100'
    if variant not in ENGINES:ENGINES[variant]=OperatingEngine(W/f'model/query_{variant}.json')
    engine=ENGINES[variant];assert engine.table_hash==r['model_sha256']
    audit=audit_serialized_log(restored,engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit'],(p.name,audit,r['audit'])
    r.update(original_full_replay_sha256=r['replay_sha256'],replay_sha256=sha(target),replay_storage='lossless-path-catalog-replay.v1',independent_replay_rechecked=True)
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return {'name':p.name,'passed':True,'full_bytes':original.stat().st_size,'compact_bytes':target.stat().st_size,'reused':False}
def main():
    p=argparse.ArgumentParser();p.add_argument('--workers',type=int,default=2);a=p.parse_args();done={};submitted=set();began=time.time()
    for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[k]='1'
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        pending={}
        while True:
            candidates=[p for p in (W/'results/runs').glob('*.json') if p.name not in submitted]
            for f in candidates[:max(0,a.workers*2-len(pending))]:pending[pool.submit(work,str(f))]=f.name;submitted.add(f.name)
            if pending:
                finished,_=wait(pending,timeout=1,return_when=FIRST_COMPLETED)
                for f in finished:
                    result=f.result();done[result['name']]=result;pending.pop(f)
                    if len(done)%20==0:print(json.dumps({'replays_verified':len(done),'elapsed_seconds':round(time.time()-began)}),flush=True)
            else:time.sleep(1)
            if len(done)==820 and (W/'results/operating_experiments.json').exists():break
    op=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf-8'));assert op['run_count']==820
    portable_runs={p.name:json.loads(p.read_text(encoding='utf-8')) for p in (W/'portable_case/results/runs').glob('*.json')};assert len(portable_runs)==820
    op['runs']=[portable_runs[Path(r['replay_file']).name.replace('.json.gz','.json')] for r in op['runs']]
    op['replay_storage']='lossless-path-catalog-replay.v1'
    (W/'portable_case/results/operating_experiments.json').write_text(json.dumps(op,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    report={'verified_count':len(done),'lossless_all':all(r['passed'] for r in done.values()),'original_compressed_bytes':sum(r['full_bytes'] for r in done.values()),'delivery_compressed_bytes':sum(r['compact_bytes'] for r in done.values()),'elapsed_seconds':time.time()-began,'scientific_results_modified':False}
    (W/'results/replay_storage_audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report),flush=True)
if __name__=='__main__':main()
