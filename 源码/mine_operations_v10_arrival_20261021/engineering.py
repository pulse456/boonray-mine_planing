"""Input-boundary tests and three short integration runs, not research samples."""
from pathlib import Path
from unittest.mock import patch
import json
import copy
import ast
import study_arrival as study
from travel_uncertainty import factor


def main():
    study.init();e=study.ENGINE
    from operations_engine import FACADE
    from arrival_dispatch import ArrivalLookaheadMCF
    from src.centralized_dispatcher import CentralizedDispatchConfig
    from src.independent_audit import audit_serialized_log
    scenario=dict(hard_constraints=True,require_shift_end_return=True,swap_arrival_safety_soc_pct=19.,
        transport_reserve_soc_pct=21.5808,return_reserve_soc_pct=19.,shovel_count=10,station_count=5,
        battery_packs_per_station=5,loading_time_variation_pct=.1,swap_service_minutes=6.,
        charge_reference_soc_pct=0.,charge_reference_minutes=75.,forecast_time_error_fraction=.05,
        execution_time_variation_fraction=.05,travel_field_bucket_min=5.,road_congestion_enabled=False)
    cfg=CentralizedDispatchConfig.from_mapping(dict(e.fixed,batch_window_min=0.))
    d=ArrivalLookaheadMCF(FACADE,e.summary,e.network,seed=20462001,scenario=scenario,truck_count=60,config=cfg)
    d._current_batch=(d.base.trucks['T01'],)
    # Planning must not access the execution field at any depth.
    with patch('uncertain_simulator.execution_factor',side_effect=AssertionError('future execution leaked')):
        bid=d.transport_bid(d.base.trucks['T01'],d.base.shovels[0],0.,0)
        assert bid is not None
    s=d.base.stations[0]
    d.base.pending_swap_arrivals={'T02':dict(predicted_arrival=10.,arrival=9999.,order=1,station=s,planned_route_soc_pct=5.)}
    one=d.base._predicted_station_wait_uncached(s,20.)
    d.base.pending_swap_arrivals['T02']['arrival']=-9999.
    two=d.base._predicted_station_wait_uncached(s,20.)
    assert one==two
    # The retained fixed-wait and return-execution guards are bytecode-equivalent
    # at AST level; only time inputs / new task prices changed.
    old=study.W.parent/'mine_operations_v9_spoil_causal_20261020'
    def method(path,cls,name):
        tree=ast.parse(path.read_text(encoding='utf-8'))
        c=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==cls)
        return ast.dump(next(x for x in c.body if isinstance(x,ast.FunctionDef) and x.name==name),include_attributes=False)
    assert method(study.W/'causal_dispatch.py','CausalClock','run')==method(old/'causal_dispatch.py','CausalClock','run')
    assert method(study.W/'runtime/src/simulator.py','SmallScaleSimulator','schedule_return')==method(old/'runtime/src/simulator.py','SmallScaleSimulator','schedule_return')
    samples=[factor(1,'a','b','dn145','empty',t,.05,5.,field) for t in range(100) for field in ['forecast','execution']]
    assert all(.95<=x<=1.05 for x in samples)
    assert factor(1,'a','b','dn145','empty',1,.05,5.,'forecast')==factor(1,'a','b','dn145','empty',2,.05,5.,'forecast')
    assert factor(1,'a','b','dn145','empty',1,.05,5.,'forecast')!=factor(1,'a','b','dn145','empty',1,.05,5.,'execution')
    smokes=[]
    structural={'route_duration_mismatch','execution_time_field_mismatch','travel_departure_metadata_mismatch',
                'route_base_duration_mismatch','truck_overlap','location_discontinuity','final_soc_mismatch'}
    for p in study.POLICIES:
        r=study.invoke(p,20462001,60,shift_min=120)
        log=r.pop('replay_log')
        assert r['kpi']['coal_tons']==0
        assert not any(x['kind'] in structural for x in r['audit']['violations']),r['audit']
        check=audit_serialized_log(log,e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert check==r['audit']
        bad=copy.deepcopy(log)
        trace=next(x for x in bad['trace_segments'] if x.get('forecast_travel_time_min') is not None and x['end']-x['start']>1)
        trace['realized_time_perturbation_min']+=1.
        tamper=audit_serialized_log(bad,e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert any(x['kind']=='execution_time_field_mismatch' for x in tamper['violations'])
        smokes.append({'policy':p,'tons':r['kpi']['total_tons'],'audit':r['audit'],
                       'travel_error':r['kpi']['travel_error_summary']})
    study.write(study.W/'results/engineering.json',{'model':e.table_hash,'tests_passed':True,
        'forecast_no_execution_field_access':True,'hidden_pending_actual_arrival_not_used':True,
        'error_bounds_and_repeatability':True,'return_guard_ast_unchanged':True,
        'independent_audit_detects_tamper':True,'smoke_runs':smokes})
    print(json.dumps({'engineering_passed':True,'smokes':len(smokes)}),flush=True)


if __name__=='__main__':main()
