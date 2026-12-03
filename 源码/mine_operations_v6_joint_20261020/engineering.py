from pathlib import Path
import json,hashlib,copy
from operations_engine import OperatingEngine,FACADE,CentralizedDispatchConfig
from src.rh_alns_dispatcher import RHALNSDispatcher
from provenance import source_path
W=Path(__file__).resolve().parent
def main():
    e=OperatingEngine();old=json.loads((W.parent/'mine_operations_v3_20261020/results/benchmark_5eaa8f7bc05c.json').read_text())['runs'];checks=[]
    for p in ['basic','fixed_0p050','ss_ambc','d3qn_mcf']:
        ref=next(r for r in old if r['parameters']['policy']==p and r['parameters']['seed']==20271441 and r['parameters']['energy_factor']==1.)
        r=e.run(p,seed=20271441)
        ignore={'scenario','run_id','decision_time_total_ms','decision_time_mean_ms','decision_time_p50_ms','decision_time_p95_ms'}
        normalized=json.loads(json.dumps(r['kpi']));diff={k:v for k,v in normalized.items() if k not in ignore and v!=ref['kpi'].get(k)}
        assert not diff,(p,diff);assert r['audit']==ref['audit']
        checks.append({'test':'archived baseline exact non-timing regression','policy':p,'passed':True});print(json.dumps(checks[-1]),flush=True)
    # The ALNS decoder is side-effect-free with regard to live operational state.
    scenario={'hard_constraints':True,'require_shift_end_return':True,'return_reserve_soc_pct':19.,'battery_packs_per_station':5,'shovel_count':20,'station_count':5,'charging_model':'linear','charge_reference_soc_pct':0.,'charge_reference_minutes':75.,'swap_service_minutes':6.,'loading_time_variation_pct':.1}
    dispatcher=RHALNSDispatcher(FACADE,e.summary,e.network,seed=20291000,scenario=scenario,truck_count=20,config=CentralizedDispatchConfig.from_mapping(e.fixed));dispatcher.base.shift_min=1260
    def live_state():
        return json.dumps({'trucks':{t.truck_id:vars(t) for t in dispatcher.base.trucks.values()},'shovels':[vars(s) for s in dispatcher.base.shovels],'stations':[vars(s) for s in dispatcher.base.stations],'dump':{m:[vars(x) for x in ss] for m,ss in dispatcher.base.dump_servers.items()},'traces':dispatcher.base.trace_segments,'reservations':dispatcher.base.reservations},sort_keys=True)
    before=live_state();out=dispatcher.clear_batch(list(dispatcher.base.trucks.values()),0.);assert before==live_state();assert len(out)==20
    checks.append({'test':'RH-ALNS planning does not mutate live queues trucks or records','passed':True})
    a=e.run('rh_alns',seed=20291000,truck_count=100);b=e.run('rh_alns',seed=20291000,truck_count=100)
    ignore={'run_id','decision_time_total_ms','decision_time_mean_ms','decision_time_p50_ms','decision_time_p95_ms'}
    assert all(v==b['kpi'][k] for k,v in a['kpi'].items() if k not in ignore)
    assert a['audit']==b['audit'];assert a['physical_audit']['passed']
    checks.append({'test':'RH-ALNS independent full-shift deterministic repeat','tons':a['kpi']['total_tons'],'passed':True})
    z=e.run('fixed_0p050',seed=20291000,truck_count=60,shovel_count=15,station_count=8,battery_packs_per_station=8,shift_min=180,include_log=True)
    stationids={x['id'] for x in FACADE.RESOURCE_LAYOUT['stations'][:8]};assert len(stationids)==8
    for sid in stationids:
        if '_P2' in sid:
            parent=sid.split('_P2')[0]
            for parking in FACADE.RESOURCE_LAYOUT['parkings']:
                a=e.network.shortest_route(sid,parking['id'],'dn145','empty');b=e.network.shortest_route(parent,parking['id'],'dn145','empty')
                assert (a.distance_m,a.travel_time_min,a.soc_delta_pct)==(b.distance_m,b.travel_time_min,b.soc_delta_pct)
    assert z['physical_audit']['passed'];checks.append({'test':'expanded independent stations exact route mapping and replay','passed':True})
    manifest=json.loads((W/'inputs/preservation.json').read_text());assert all(hashlib.sha256(source_path(p).read_bytes()).hexdigest()==h for p,h in manifest.items())
    (W/'results/engineering.json').write_text(json.dumps({'model_sha256':e.table_hash,'passed':True,'checks':checks},indent=2),encoding='utf8')
    print(json.dumps({'complete':True,'model':e.table_hash}),flush=True)
if __name__=='__main__':main()
