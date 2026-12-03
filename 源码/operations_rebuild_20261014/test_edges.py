from pathlib import Path
import urllib.request,urllib.error,json,time
W=Path(__file__).resolve().parent;B='http://127.0.0.1:8766'
def req(path,body=None):
    data=None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(B+path,data=data),timeout=60) as r:return json.load(r)
def wait(j):
    deadline=time.time()+90
    while time.time()<deadline:
        r=req('/api/jobs/'+j['job_id'])
        if r['state']!='running':return r
        time.sleep(.5)
    raise TimeoutError()
checks={}
m=req('/api/map');assert len(m['segments'])==5710 and len(m['facilities'])>0;checks['anonymous_road_map']=True
for name,p in [('fractional_resource',{'scenario':{'truck_count':20.5}}),('nonpositive_goal',{'target_tons':0}),('too_many_variants',{'scenario_variants':[{'truck_count':i} for i in range(10,16)]})]:
    r=wait(req('/api/run',p));assert r['state']=='failed';checks[name]=True
for name,data in [('missing_json_fields',[{'task_id':'x'}]),('empty_tasks',[])]:
    try:req('/api/import?name=boundary-test.json',data);raise AssertionError(name)
    except urllib.error.HTTPError as e:assert e.code==400
    checks[name]=True
data=[{'task_id':'example-only','rt_message':[],'actual_start_time':'2026-06-08T00:00:00','actual_end_time':'2026-06-08T00:01:00'}]
r=req('/api/import?name=example-test.json',data);assert r['model_changed'] is False;checks['import_no_model_change']=True
p={'policies':['fixed_0p050'],'replicates':1,'target_tons':5000,'scenario':{'truck_count':20,'shift_min':120},'scenario_variants':[{'truck_count':20},{'truck_count':30}],'cost_parameters':{'energy_price_per_kwh':1}}
r=wait(req('/api/run',p));assert r['state']=='complete';xs=r['result']['results'];assert len(xs)==2
assert xs[0]['kpi']['total_tons']==5700 and xs[0]['kpi']['shift_minutes']==120
assert all(x['eligible_for_recommendation'] for x in xs);checks['deduplicate_configurations']=True;checks['goal_and_audit_gate']=True;checks['deterministic_physical_result']=True;checks['export_shift_metadata']=True
(W/'results/software_edge_checks.json').write_text(json.dumps({'checks':checks,'job_id':r['result']['job_id']},ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(checks,ensure_ascii=False))
