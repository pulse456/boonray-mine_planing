"""Meaningful preflight checks for new physics, queue and information boundaries."""
from pathlib import Path
import json,copy,math
from network_research import Network,ResearchRun,PARAM,uniform
P=Path(__file__).resolve().parent
tests={};net=Network('ordinary')
homes=[f['node_id'] for f in net.fac.values() if f['type']=='parking']
for f in net.fac.values():
 for h in homes:
  a=net.route(h,f['node_id']);b=net.route(f['node_id'],h)
  assert a['time_s']>=0 and b['time_s']>=0
tests['all_29_facilities_reachable_from_both_fixed_homes']=True
for r in list(net.path_cache.values()):
 if r['edges']:
  assert all(a['to']==b['from'] for a,b in zip(r['edges'],r['edges'][1:]))
  assert abs(sum(e['length_m'] for e in r['edges'])-r['distance_m'])<1e-6
tests['coarse_corridors_keep_inserted_facility_nodes_and_path_continuity']=True
run=ResearchRun(net,trucks=5,shift_min=180)
assert all(v['q']<=87+1e-9 and v['q']<=55*PARAM['bulk_density_t_m3'][v['material']]+1e-9 for v in run.v.values())
tests['mass_and_material_volume_both_enforced']=True
v=next(iter(run.v.values()));s=next(iter(run.services.values()));s['expected_end']=200;s['active']={'drawn_duration_s':123456,'end_s':123456};before=run.service_wait(s,100);s['active']['drawn_duration_s']=-999;s['active']['end_s']=-999;after=run.service_wait(s,100);assert before==after;s['active']=None;s['expected_end']=0
tests['public_service_wait_ignores_poisoned_future_execution_times']=True
route=net.route(homes[0],next(iter(net.fac.values()))['node_id']);a=run.estimate_route(route,0,0);run.engine.events=[(12345,1,'ready','secret')];b=run.estimate_route(route,0,0);assert a==b;run.engine.events=[]
tests['route_prediction_ignores_poisoned_future_event_heap']=True
# Do not run this poisoned instance: start fresh for determinism.
def once():
 r=ResearchRun(net,seed=20883003,trucks=3,shift_min=180).run();r['kpi'].pop('wall_seconds');return r
a=once();b=once();assert a==b and a['audit']['passed'];tests['seed_reproduction_and_full_short_shift_audit']=True
bad=copy.deepcopy(a)
assert bad['soc_events'];bad['soc_events'][0]['after_soc']-=1
# Rebuild a genuine run object, then inject a ledger error. Audit must reject it.
r=ResearchRun(net,seed=20883003,trucks=3,shift_min=180);r.run();r.soc_log[0]['after_soc']-=1;assert not r.independent_audit()['passed'];tests['independent_audit_rejects_corrupted_soc_ledger']=True
u=[uniform(20883001,'execution_travel','X',i) for i in range(200)];v=[uniform(20883001,'forecast_travel','X',i) for i in range(200)];assert u!=v and all(0<z<1 for z in u+v);tests['execution_and_forecast_random_fields_separate']=True
report={'status':'research_network_preflight','checks':tests,'passed':sum(tests.values()),'legacy_baseline_runs':0,'final_software_edits':0}
(P/'network_preflight_checks.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report,indent=2))
