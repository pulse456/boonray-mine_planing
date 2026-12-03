"""Pre-registered physical-scenario exploration; only new reference controller.

Every completed record, including audit failure, remains in the result set.
Exact compatible new-model records are reused. Archived baseline records are
never read as comparators and their methods are never launched.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import sys,json,hashlib,gzip,subprocess,time,traceback
P=Path(__file__).resolve().parent;OUT=P/'network_runs/v3';OUT.mkdir(parents=True,exist_ok=True)
SEEDS=[20883001,20883002,20883003]
jobs=[{'mode':mode,'narrow_m':300,'fraction':q,'seed':s} for mode in ['ordinary','narrow'] for q in [.5,.7,.85,1.] for s in SEEDS]
jobs += [{'mode':mode,'narrow_m':length,'fraction':1.,'seed':s} for mode,length in [('free',300),('narrow',100)] for s in SEEDS]
code={f:hashlib.sha256((P/f).read_bytes()).hexdigest() for f in ['network_research.py','meso_traffic_prototype.py']}
plan={'schema':'network-exploration-plan.v1','registered_before_remaining_runs':True,'case':'mixed','trucks':100,'shift_min':1260,'controller':'fixed observable reference calendar heuristic','jobs':jobs,'code_sha256':code,'seeds_role':'exploration, never fresh independent confirmation','reuse_exact_new_model_records':True,'audit_failures_preserved':True,'legacy_baseline_runs':0,'comparison_scope':'physical scenario effects within new research model only'}
planfile=P/'network_exploration_plan.json'
if planfile.exists():assert json.loads(planfile.read_text(encoding='utf8'))==plan,'plan already frozen with different settings'
else:planfile.write_text(json.dumps(plan,indent=2),encoding='utf8')
logs=P/'network_exploration_logs';logs.mkdir(exist_ok=True)
def name(j):return f'mixed_{j["mode"]}_{j["narrow_m"]:g}m_q{j["fraction"]:g}_n100_s{j["seed"]}_T1260'
def read_result(file):
 with gzip.open(file,'rt',encoding='utf8') as f:d=json.load(f)
 assert d['implementation_sha256']==code,'incompatible new research implementation'
 return {'file':str(file),'kpi':d['kpi'],'audit_passed':d['audit']['passed'],'audit_error_counts':{k:sum(e['kind']==k for e in d['audit']['errors']) for k in sorted({e['kind'] for e in d['audit']['errors']})},'job':d['run_config']}
def work(j):
 key=name(j);file=OUT/(key+'.json.gz')
 try:
  if file.exists():return {**read_result(file),'reused':True}
  assert all(hashlib.sha256((P/f).read_bytes()).hexdigest()==h for f,h in code.items()),'code changed after plan registration'
  args=[sys.executable,'-X','utf8',str(P/'network_research.py'),'--mode',j['mode'],'--narrow-m',str(j['narrow_m']),'--fraction',str(j['fraction']),'--seed',str(j['seed']),'--output',str(file)]
  with (logs/(key+'.log')).open('w',encoding='utf8') as log:r=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT)
  if r.returncode!=0:return {'job':j,'failed':True,'exit_code':r.returncode,'log':str(logs/(key+'.log'))}
  return {**read_result(file),'reused':False}
 except Exception:return {'job':j,'failed':True,'traceback':traceback.format_exc()}
def main():
 started=time.time();done=[]
 with ThreadPoolExecutor(max_workers=3) as pool:
  futures=[pool.submit(work,j) for j in jobs]
  for fut in as_completed(futures):
   r=fut.result();done.append(r)
   progress={'completed_jobs':len(done),'planned_jobs':len(jobs),'elapsed_s':time.time()-started,'results':done,'baseline_reruns':0}
   temp=P/'network_exploration_progress.json.partial';temp.write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf8');temp.replace(P/'network_exploration_progress.json')
   print(json.dumps({'completed':len(done),'planned':len(jobs),'job':r.get('job'),'reused':r.get('reused'),'failed':r.get('failed',False),'audit_passed':r.get('audit_passed'),'tons':r.get('kpi',{}).get('total_tons'),'elapsed_s':round(time.time()-started)},ensure_ascii=False),flush=True)
 print('NETWORK_EXPLORATION_TERMINAL',flush=True)
if __name__=='__main__':main()
