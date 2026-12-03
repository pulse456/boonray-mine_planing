"""Independent replay analysis; no historical policy is ever executed."""
from pathlib import Path
from collections import Counter,defaultdict
import statistics as st
import math
import experiment as e

NAMES={'ss_ambc_b_fair':'公平前瞻B V2','ss_ambc_b_chain':'任务链B V1','ss_ambc_b':'原SS-AMBC-B',
       'alns':'ALNS','immediate_mcf':'立即MCF'}
ORDER=list(NAMES)
METRICS=['total_tons','coal_tons','spoil_tons','swap_count','preventive_swap_count','forced_swap_count',
 'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','half_shift_return_count','before_endgame_return_count',
 'mean_return_clock_min','returned_trucks','avg_shovel_utilization_pct','load_queue_min','dump_queue_min',
 'swap_queue_min','dispatch_hold_min','equivalent_kwh_per_t','empty_distance_ratio','mean_batch_size',
 'mean_batch_window_min','charging_minutes_mean','charging_slot_utilization_pct','unit_example_cost',
 'inventory_wait_min','swap_wait_per_event_min','tons_per_swap','empty_minutes_per_trip',
 'after_return_parked_min','empty_distance_km','loaded_distance_km','swap_travel_km']

def ci(values):
    from scipy.stats import t
    values=list(values);m=st.mean(values)
    half=float(t.ppf(.975,len(values)-1))*st.stdev(values)/math.sqrt(len(values)) if len(values)>1 else 0
    return [m-half,m+half]

def raw_groups():
    new=e.read(e.R/'completed.json')['runs'];assert len(new)==20
    previous=e.read(e.OLD/'completed.json')['runs']
    six=[r for r in e.read(e.HIST/'formal/mixed.json')['runs'] if r['label'] in ['ss_ambc_b','alns']]
    immediate=[r for r in e.read(e.PARENT/'results/confirmation/mixed/completed.json')['runs']
               if r['label']=='immediate_mcf' and r['job']['group']=='main']
    return new+previous+six+immediate

def enrich(row):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from joint_fields import SPEC
    p=row['label'];root=e.R if p=='ss_ambc_b_fair' else e.OLD if p=='ss_ambc_b_chain' else e.PARENT if p=='immediate_mcf' else e.HIST
    path=root/row['replay_file'];assert e.sha(path)==row['replay_sha256']
    log=load(path);sc=log['scenario']
    assert all(sc[k]==v for k,v in SPEC.items())
    assert row.get('parent_model_sha256',row['model_sha256'])==e.ENGINE.table_hash
    assert [row['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
    if p=='ss_ambc_b_fair':
        assert row['design_sha256']==e.sha(e.R/'design.json')
        audit=audit_serialized_log(log,e.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert audit==row['audit']
    k=dict(row['kpi']);k.update(e.extra_metrics(log))
    k['charging_minutes_mean']=st.mean(c['charge_minutes'] for c in log['charging_events']) if log['charging_events'] else None
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/max(1,k['total_tons'])
    k['inventory_wait_min']=sum(max(0,min(c['service_start'],c['previous_ready_at'])-c['arrival_time']) for c in log['charging_events'])
    k['swap_wait_per_event_min']=k['swap_queue_min']/max(1,k['swap_count'])
    k['tons_per_swap']=k['total_tons']/max(1,k['swap_count'])
    state=Counter()
    for v in log['trace_segments']:state[v['state']]+=max(0,min(1260,v['end'])-v['start'])
    k['empty_minutes_per_trip']=state['to_loader']/max(1,k['completed_trips'])
    k['after_return_parked_min']=sum(max(0,1260-v['time']) for v in log['return_events'])
    k['swap_travel_km']=sum(e.ENGINE.network.shortest_route(v['from'],v['to'],v['truck_type'],'empty').distance_m/1000
                             for v in log['trace_segments'] if v['state']=='to_swap')
    soc=[v['soc_pct'] for v in log['swap_arrival_events']]
    assert not soc or abs(min(soc)-k['swap_arrival_soc_min_pct'])<1e-9
    for c in log['charging_events']:
        assert abs(c['charge_minutes']-75*(1-max(0,min(100,c['arrival_soc_pct']))/100))<1e-8
    bins=[0,210,420,630,840,1050,1260]
    waitfollow=Counter();waiting=set();exitreasons=Counter()
    for a in k.get('chain_decisions',[]):
        tid=a['truck']
        if a['kind']=='wait':waiting.add(tid)
        elif a['kind'] in ['transport','swap','return','hold']:
            if tid in waiting:waitfollow[a['kind']]+=1;waiting.remove(tid)
            if a['kind']=='return':exitreasons[a.get('reason','unspecified')]+=1
    return dict(policy=p,seed=row['parameters']['seed'],kpi={key:k.get(key) for key in METRICS},
       shovel_jobs=k['shovel_jobs'],station_counts=k['station_service_counts'],state_minutes=dict(state),
       cumulative_tons=[sum(x['payload_t'] for x in log['production_events'] if x['time']<=at) for at in bins],
       cumulative_returns=[sum(x['time']<=at for x in log['return_events']) for at in bins],
       audit=row['audit'],elapsed_seconds=row['elapsed_seconds'],wait_followups=dict(waitfollow),
       exit_reasons=dict(exitreasons),chain_diagnostics=k.get('chain_diagnostics',{}),
       source_replay=str(path),replay_sha256=row['replay_sha256'])

def summarize(rows):
    g=dict(n=len(rows),audit_passed=sum(r['audit']['passed'] for r in rows))
    for key in METRICS:
        values=[r['kpi'][key] for r in rows if r['kpi'].get(key) is not None]
        g[key]=st.mean(values) if values else None
    g['tons_ci95']=ci(r['kpi']['total_tons'] for r in rows)
    g['worst_arrival_soc_pct']=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows)
    g['elapsed_seconds']=st.mean(r['elapsed_seconds'] for r in rows)
    for field in ['shovel_jobs','station_counts','state_minutes']:
        keys=set().union(*(r[field] for r in rows))
        g[field]={k:st.mean(r[field].get(k,0) for r in rows) for k in sorted(keys)}
    for field in ['wait_followups','exit_reasons','chain_diagnostics']:
        counts=Counter()
        for r in rows:counts.update(r[field])
        g[field]=dict(counts)
    g['cumulative_tons']=[st.mean(r['cumulative_tons'][i] for r in rows) for i in range(7)]
    g['cumulative_returns']=[st.mean(r['cumulative_returns'][i] for r in rows) for i in range(7)]
    g['violations']=dict(Counter(v['kind'] for r in rows for v in r['audit']['violations']))
    return g

def paired(rows,policy):
    from scipy.stats import ttest_1samp
    import numpy as np
    n={r['seed']:r for r in rows if r['policy']=='ss_ambc_b_fair'}
    b={r['seed']:r for r in rows if r['policy']==policy}
    assert set(n)==set(b)==set(e.TEST)
    d={}
    for key in ['total_tons','coal_tons','spoil_tons','swap_count','half_shift_return_count',
                'mean_return_clock_min','swap_arrival_soc_min_pct','unit_example_cost']:
        values=[n[s]['kpi'][key]-b[s]['kpi'][key] for s in e.TEST];mean=st.mean(values)
        p=float(ttest_1samp(values,0).pvalue) if st.stdev(values)>0 else (1. if mean==0 else 0.)
        rng=np.random.default_rng(20989101);arr=np.asarray(values)
        bootstrap=np.mean(arr[rng.integers(0,len(arr),(10000,len(arr)))],axis=1)
        d[key]=dict(mean_difference=mean,ci95=ci(values),bootstrap_ci95=list(map(float,np.quantile(bootstrap,[.025,.975]))),
            raw_p=p,wins=sum(x>0 for x in values),ties=sum(x==0 for x in values),losses=sum(x<0 for x in values))
    return d

def main():
    e.init();e.freeze()
    raw=raw_groups()
    cache_path=e.R/'historical_replay_metrics.json'
    cached={(r['policy'],r['seed']):r for r in e.read(cache_path)['runs']} if cache_path.exists() else {}
    rows=[]
    for row in raw:
        key=(row['label'],row['parameters']['seed'])
        if row['label']!='ss_ambc_b_fair' and key in cached:
            saved=cached[key]
            assert saved['replay_sha256']==row['replay_sha256']==e.sha(Path(saved['source_replay']))
            rows.append(saved)
        else:rows.append(enrich(row))
    assert len(rows)==100 and all(sum(r['policy']==p for r in rows)==20 for p in ORDER)
    groups={p:summarize([r for r in rows if r['policy']==p]) for p in ORDER}
    pairs={p:paired(rows,p) for p in ['ss_ambc_b_chain','ss_ambc_b','alns']}
    last=0.
    for i,p in enumerate(sorted(pairs,key=lambda p:pairs[p]['total_tons']['raw_p'])):
        last=max(last,min(1,(3-i)*pairs[p]['total_tons']['raw_p']));pairs[p]['total_tons']['holm_p']=last
    data=dict(groups=groups,paired=pairs,rows=rows,new_formal_runs=20,old_method_runs=0,
      exploratory=True,immediate_unpaired=True,
      all_sources_unchanged=all(e.sha(Path(p))==h for p,h in e.read(e.R/'design.json')['sources'].items()))
    e.write(e.R/'analysis.json',data)
    import csv
    with (e.R/'逐次指标.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['policy','seed','audit_passed']+METRICS);writer.writeheader()
        for r in rows:writer.writerow(dict(policy=r['policy'],seed=r['seed'],audit_passed=r['audit']['passed'],**r['kpi']))
    print({p:{k:g[k] for k in ['total_tons','swap_count','half_shift_return_count','swap_arrival_soc_min_pct','audit_passed']} for p,g in groups.items()})

if __name__=='__main__':main()
