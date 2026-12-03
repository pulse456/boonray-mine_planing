"""Read-only archived comparison, with run-seed rather than trip inference."""
from collections import Counter,defaultdict
from pathlib import Path
import statistics as st
import math
import json
from bisect import bisect_right
import experiment as e

ORDER=['ss_ambc_b_consistent','ss_ambc_b_fair','alns']
NAMES=dict(ss_ambc_b_consistent='意向V3修正版',ss_ambc_b_fair='公平前瞻V2',alns='ALNS')
METRICS=['total_tons','coal_tons','spoil_tons','swap_count','preventive_swap_count','forced_swap_count',
 'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','half_shift_return_count','before_endgame_return_count',
 'mean_return_clock_min','returned_trucks','avg_shovel_utilization_pct','load_queue_min','dump_queue_min',
 'swap_queue_min','dispatch_hold_min','equivalent_kwh_per_t','empty_distance_ratio','mean_batch_size',
 'mean_batch_window_min','charging_minutes_mean','charging_slot_utilization_pct','unit_example_cost',
 'inventory_wait_min','swap_wait_per_event_min','tons_per_swap','empty_minutes_per_trip',
 'after_return_parked_min','empty_distance_km','loaded_distance_km','swap_travel_km',
 'unit_energy_cost','unit_swap_cost','unit_fixed_cost']

def ci(values):
    from scipy.stats import t
    values=list(values);m=st.mean(values);half=float(t.ppf(.975,len(values)-1))*st.stdev(values)/math.sqrt(len(values))
    return [m-half,m+half]

def enrich(row):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from joint_fields import SPEC
    path=e.R/row['replay_file'];assert e.sha(path)==row['replay_sha256']
    log=load(path);assert all(log['scenario'][k]==v for k,v in SPEC.items())
    assert row['parent_model_sha256']==e.ENGINE.table_hash
    assert row['design_sha256']==e.sha(e.R/'design.json')
    assert audit_serialized_log(log,e.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)==row['audit']
    k=dict(row['kpi']);k.update(e.extra_metrics(log))
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/max(1,k['total_tons'])
    k['inventory_wait_min']=sum(max(0,min(c['service_start'],c['previous_ready_at'])-c['arrival_time']) for c in log['charging_events'])
    k['swap_wait_per_event_min']=k['swap_queue_min']/max(1,k['swap_count'])
    k['tons_per_swap']=k['total_tons']/max(1,k['swap_count'])
    states=Counter();by_shovel=defaultdict(lambda:[0,0.,0.,0.])
    for x in log['trace_segments']:
        states[x['state']]+=max(0,min(1260,x['end'])-x['start'])
        if x['state']=='to_loader':
            z=by_shovel[x['to']];z[0]+=1;z[1]+=x['end']-x['start'];z[2]+=x.get('distance_m',0)/1000
            z[3]+=x.get('realized_soc_delta_pct',0)
    k['empty_minutes_per_trip']=states['to_loader']/max(1,k['completed_trips'])
    k['after_return_parked_min']=sum(max(0,1260-v['time']) for v in log['return_events'])
    k['swap_travel_km']=sum(e.ENGINE.network.shortest_route(v['from'],v['to'],v['truck_type'],'empty').distance_m/1000
      for v in log['trace_segments'] if v['state']=='to_swap')
    soc=[v['soc_pct'] for v in log['swap_arrival_events']]
    assert abs(min(soc)-k['swap_arrival_soc_min_pct'])<1e-9
    for c in log['charging_events']:assert abs(c['charge_minutes']-75*(1-max(0,min(100,c['arrival_soc_pct']))/100))<1e-8
    bins=[0,210,420,630,840,1050,1260]
    completions=defaultdict(list)
    for x in log['trace_segments']:
        if x['state'] in ['dumping','swapping']:completions[x['truck_id']].append(x['end'])
    for values in completions.values():values.sort()
    errors=[]
    for intent in k.get('intent_calendar_trace',[]):
        # Trace endpoints are rounded to 0.001 min; skip the just-observed
        # preceding task even when its displayed time rounds upward.
        values=completions[intent['truck']];i=bisect_right(values,intent['created']+.002)
        if i<len(values):errors.append(values[i]-intent['release'])
    return dict(policy=row['label'],seed=row['parameters']['seed'],kpi={key:k.get(key) for key in METRICS},
      shovel_jobs=k['shovel_jobs'],station_counts=k['station_service_counts'],state_minutes=dict(states),
      cumulative_tons=[sum(x['payload_t'] for x in log['production_events'] if x['time']<=at) for at in bins],
      cumulative_returns=[sum(x['time']<=at for x in log['return_events']) for at in bins],audit=row['audit'],
      elapsed_seconds=row['elapsed_seconds'],chain_diagnostics=k.get('chain_diagnostics',{}),
      intent_trigger_counts=k.get('intent_trigger_counts',{}),joint_score_calls=k.get('joint_score_calls',0),
      intent_release_error_mean_min=st.mean(errors) if errors else None,
      intent_release_error_mae_min=st.mean(abs(x) for x in errors) if errors else None,
      intent_release_within_one_min_fraction=st.mean(abs(x)<=1 for x in errors) if errors else None,
      per_shovel_empty={key:dict(approaches=z[0],minutes=z[1],km=z[2],soc=z[3]) for key,z in by_shovel.items()},
      source_replay=str(path),replay_sha256=row['replay_sha256'])

def summarize(rows):
    g=dict(n=len(rows),audit_passed=sum(r['audit']['passed'] for r in rows))
    for key in METRICS:
        values=[r['kpi'][key] for r in rows if r['kpi'].get(key) is not None]
        g[key]=st.mean(values) if values else None
    g['tons_ci95']=ci(r['kpi']['total_tons'] for r in rows)
    g['tons_sd']=st.stdev(r['kpi']['total_tons'] for r in rows)
    g['tons_min']=min(r['kpi']['total_tons'] for r in rows)
    g['tons_max']=max(r['kpi']['total_tons'] for r in rows)
    g['worst_arrival_soc_pct']=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows)
    g['elapsed_seconds']=st.mean(r['elapsed_seconds'] for r in rows)
    for key in ['joint_score_calls','intent_release_error_mean_min','intent_release_error_mae_min','intent_release_within_one_min_fraction']:
        values=[r[key] for r in rows if r.get(key) is not None]
        g[key]=st.mean(values) if values else None
    for field in ['shovel_jobs','station_counts','state_minutes']:
        keys=set().union(*(r[field] for r in rows));g[field]={k:st.mean(r[field].get(k,0) for r in rows) for k in sorted(keys)}
    for field in ['chain_diagnostics','intent_trigger_counts']:
        d=Counter()
        for r in rows:d.update(r.get(field,{}))
        g[field]=dict(d)
    g['cumulative_tons']=[st.mean(r['cumulative_tons'][i] for r in rows) for i in range(7)]
    g['cumulative_returns']=[st.mean(r['cumulative_returns'][i] for r in rows) for i in range(7)]
    g['violations']=dict(Counter(v['kind'] for r in rows for v in r['audit']['violations']))
    return g

def main():
    e.init();e.freeze()
    new=e.read(e.R/'completed.json')['runs'];assert len(new)==20
    cached=e.read(e.OLD/'analysis.json')['rows']
    old=[r for r in cached if r['policy'] in ['ss_ambc_b_fair','alns']]
    assert len(old)==40
    for r in old:assert e.sha(Path(r['source_replay']))==r['replay_sha256']
    rows=[enrich(r) for r in new]+old
    for row in rows:
        k=row['kpi'];k['unit_energy_cost']=k['equivalent_kwh_per_t']
        k['unit_swap_cost']=20*k['swap_count']/k['total_tons'];k['unit_fixed_cost']=45150/k['total_tons']
        assert abs(k['unit_energy_cost']+k['unit_swap_cost']+k['unit_fixed_cost']-k['unit_example_cost'])<1e-8
    groups={p:summarize([r for r in rows if r['policy']==p]) for p in ORDER}
    from scipy.stats import ttest_1samp
    pairs={};pvalues=[]
    for p in ORDER[1:]:
        n={r['seed']:r for r in rows if r['policy']==ORDER[0]};b={r['seed']:r for r in rows if r['policy']==p}
        assert set(n)==set(b)==set(e.TEST)
        pairs[p]={}
        for key in ['total_tons','coal_tons','spoil_tons','empty_minutes_per_trip','empty_distance_ratio',
                    'equivalent_kwh_per_t','swap_count','swap_arrival_soc_min_pct','unit_example_cost']:
            values=[n[s]['kpi'][key]-b[s]['kpi'][key] for s in e.TEST]
            pv=float(ttest_1samp(values,0).pvalue) if st.stdev(values)>0 else (1. if not values[0] else 0.)
            pairs[p][key]=dict(mean_difference=st.mean(values),ci95=ci(values),raw_p=pv,
              positive=sum(x>0 for x in values),zero=sum(x==0 for x in values),negative=sum(x<0 for x in values))
            if key in ['total_tons','empty_minutes_per_trip','swap_count','unit_example_cost']:pvalues.append((pv,p,key))
    previous=0.
    for i,(pv,p,key) in enumerate(sorted(pvalues)):
        previous=max(previous,min(1,(len(pvalues)-i)*pv));pairs[p][key]['holm_p']=previous
    data=dict(groups=groups,paired=pairs,rows=rows,new_formal_runs=20,old_method_runs=0,
      exploratory=True,all_sources_unchanged=True)
    e.write(e.R/'analysis.json',data)
    import csv
    with (e.R/'逐次指标.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['policy','seed','audit_passed']+METRICS);w.writeheader()
        for r in rows:w.writerow(dict(policy=r['policy'],seed=r['seed'],audit_passed=r['audit']['passed'],**r['kpi']))
    print(json.dumps({p:{k:g[k] for k in ['total_tons','empty_minutes_per_trip','unit_example_cost','swap_count','audit_passed']} for p,g in groups.items()},ensure_ascii=False))

if __name__=='__main__':main()


