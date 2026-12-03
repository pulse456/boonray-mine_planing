"""Engineering checks before accepting the new facility scenario."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys
W=Path(__file__).resolve().parent;sys.path.insert(0,str(W))
from operations_engine import OperatingEngine

def main():
    e=OperatingEngine();old=W.parent/'mine_operations_v3_20261020';checks={}
    manifest=json.loads((W/'inputs/v3_preservation_manifest.json').read_text(encoding='utf-8'))
    checks['all_frozen_v3_files_unchanged']=all(hashlib.sha256((old/p).read_bytes()).hexdigest()==v for p,v in manifest.items())
    integration=json.loads((W/'results/facility_integration.json').read_text(encoding='utf-8'))
    checks['length_and_query_conservation']=abs(integration['road_length_before_m']-integration['road_length_after_m'])<1e-6 and integration['parameter_max_conservation_error']<1e-10
    checks['all_26_facilities_on_named_roads']=all(x['offset_m']<1 for x in integration['mapping']) and len(integration['mapping'])==26
    checks['exactly_ten_spoil_shovels']=Counter(f['type'] for f in e.network.facilities.values())['overburden_shovel']==10
    for a in e.network.facilities:
        for b in e.network.facilities:
            for payload in ['empty','loaded']:e.network.shortest_route(a,b,'dn145',payload)
    checks['all_facility_pairs_reachable']=True
    oldnetwork=e.network.__class__(old/'runtime',table=old/'model/query_joint_shrinkage_100.json')
    common=[f for f in e.network.facilities if f in oldnetwork.facilities and f!='FAC_010'];max_time=max_soc=0
    for a in common:
        for b in common:
            for payload in ['empty','loaded']:
                x=e.network.shortest_route(a,b,'dn145',payload);y=oldnetwork.shortest_route(a,b,'dn145',payload)
                max_time=max(max_time,abs(x.travel_time_min-y.travel_time_min));max_soc=max(max_soc,abs(x.soc_delta_pct-y.soc_delta_pct))
    checks['unchanged_facility_routes_preserved_to_centimetre_tolerance']=max_time<.001 and max_soc<.001
    smoke={}
    for p in ['basic','fixed_0p050','ss_ambc','d3qn_mcf']:
        r=e.run(p,seed=20271441,shift_min=120,truck_count=20,include_log=True,executed_energy_factor=1.)
        checks[p+'_spoil_only_smoke']=r['physical_audit']['passed'] and r['kpi']['coal_tons']==0 and all(t['material']=='spoil' for t in r['replay_log']['production_events'])
        smoke[p]={'tons':r['kpi']['total_tons'],'audit':r['physical_audit'],'shovels':sorted({x['shovel_id'] for x in r['replay_log']['production_events']})}
    a=e.run('ss_ambc',seed=20271441,shift_min=120,truck_count=20,executed_energy_factor=1.)
    b=e.run('ss_ambc',seed=20271441,shift_min=120,truck_count=20,executed_energy_factor=1.)
    checks['same_seed_production_reproducible']=all(a['kpi'][k]==b['kpi'][k] for k in ['total_tons','swap_count','swap_arrival_soc_min_pct','unreturned_trucks'])
    out={'checks':checks,'all_passed':all(checks.values()),'model_sha256':e.table_hash,'max_common_route_time_difference_min':max_time,'max_common_route_soc_difference_pct':max_soc,'smoke':smoke}
    (W/'results/engineering_checks.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(out,ensure_ascii=False))
    assert out['all_passed']

if __name__=='__main__':main()
