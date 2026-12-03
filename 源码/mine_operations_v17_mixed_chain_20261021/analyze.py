"""Read-only baseline reuse, independent replay and exploratory statistics."""
from collections import Counter
from pathlib import Path
import math
import statistics as st
import experiment as e

NAMES={'ss_ambc_b_chain':'任务链改进B','ss_ambc_b':'原SS-AMBC-B','immediate_mcf':'立即MCF','alns':'ALNS'}
ORDER=list(NAMES)
METRICS=['total_tons','coal_tons','spoil_tons','swap_count','preventive_swap_count','forced_swap_count',
 'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
 'half_shift_return_count','before_endgame_return_count','mean_return_clock_min','returned_trucks',
 'avg_shovel_utilization_pct','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min',
 'equivalent_kwh_per_t','empty_distance_ratio','batch_count','mean_batch_size','mean_batch_window_min']

def ci(values):
    from scipy.stats import t
    values=list(values);m=st.mean(values)
    h=float(t.ppf(.975,len(values)-1))*st.stdev(values)/math.sqrt(len(values)) if len(values)>1 else 0
    return [m-h,m+h]

def bootstrap(values):
    import numpy as np
    a=np.asarray(values,dtype=float);rng=np.random.default_rng(20989001)
    means=np.mean(a[rng.integers(0,len(a),size=(10000,len(a)))],axis=1)
    return list(map(float,np.quantile(means,[.025,.975])))

def load_baselines():
    six=e.read(e.HIST/'formal/mixed.json')['runs']
    rows=[dict(r) for r in six if r['label'] in ['ss_ambc_b','alns']]
    old=e.read(e.PARENT/'results/confirmation/mixed/completed.json')['runs']
    rows += [dict(r) for r in old if r['label']=='immediate_mcf' and r['job']['group']=='main']
    assert all(sum(r['label']==p for r in rows)==20 for p in ['ss_ambc_b','alns','immediate_mcf'])
    return rows

def enrich(r):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from joint_fields import SPEC
    policy=r['label']
    root=e.R if policy=='ss_ambc_b_chain' else e.PARENT if policy=='immediate_mcf' else e.HIST
    path=root/r['replay_file']
    assert e.sha(path)==r['replay_sha256']
    log=load(path)
    assert all(log['scenario'][k]==v for k,v in SPEC.items())
    assert r['parameters']['truck_count']==100 and r['parameters']['shovel_count']==10
    assert r['parameters']['station_count']==5 and r['parameters']['battery_packs_per_station']==5
    assert r['parameters']['shift_min']==1260
    if policy=='ss_ambc_b_chain':
        audit=audit_serialized_log(log,e.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert audit==r['audit']
        assert r['parent_model_sha256']==e.ENGINE.table_hash
    else:
        assert r.get('parent_model_sha256',r['model_sha256'])==e.ENGINE.table_hash,'Historical physical model differs'
    k=dict(r['kpi']);k.update(e.metrics(log))
    k['worst_arrival_soc_pct']=min([v['soc_pct'] for v in log['swap_arrival_events']],default=None)
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+1260/60*(10*100+100*10+20*5+2*5*5)+20*k['swap_count'])/max(1,k['total_tons'])
    k['charging_minutes_mean']=st.mean([v['charge_minutes'] for v in log['charging_events']]) if log['charging_events'] else None
    k['swap_travel_km']=sum(e.ENGINE.network.shortest_route(v['from'],v['to'],v['truck_type'],'empty').distance_m/1000
                              for v in log['trace_segments'] if v['state']=='to_swap')
    k['tons_per_swap']=k['total_tons']/max(1,k['swap_count'])
    bins=[0,210,420,630,840,1050,1260]
    cumulative=[sum(v['payload_t'] for v in log['production_events'] if v['time']<=t) for t in bins]
    returns=[sum(v['time']<=t for v in log['return_events']) for t in bins]
    # Check support and no accidental change in actual SOC or charging model.
    soc=[v['soc_pct'] for v in log['swap_arrival_events']]
    assert not soc or abs(min(soc)-k['swap_arrival_soc_min_pct'])<1e-9
    for c in log['charging_events']:
        assert abs(c['charge_minutes']-75*(1-max(0,min(100,c['arrival_soc_pct']))/100))<1e-8
    return dict(policy=policy,seed=r['parameters']['seed'],kpi=k,audit=r['audit'],
                elapsed_seconds=r['elapsed_seconds'],bins=bins,cumulative_tons=cumulative,cumulative_returns=returns,
                source_replay=str(path),replay_sha256=r['replay_sha256'])

def summarize(rows):
    d={'n':len(rows),'audit_passed':sum(r['audit']['passed'] for r in rows)}
    for key in METRICS+['unit_example_cost','charging_minutes_mean','swap_travel_km','tons_per_swap']:
        vals=[r['kpi'][key] for r in rows if r['kpi'].get(key) is not None]
        d[key]=st.mean(vals) if vals else None
    d['total_tons_ci95']=ci(r['kpi']['total_tons'] for r in rows)
    d['minimum_arrival_soc_ci95']=ci(r['kpi']['swap_arrival_soc_min_pct'] for r in rows)
    d['worst_arrival_soc_pct']=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows)
    d['mean_run_seconds']=st.mean(r['elapsed_seconds'] for r in rows)
    d['cumulative_tons']=[st.mean(r['cumulative_tons'][j] for r in rows) for j in range(7)]
    d['cumulative_returns']=[st.mean(r['cumulative_returns'][j] for r in rows) for j in range(7)]
    d['violations']=dict(Counter(v['kind'] for r in rows for v in r['audit']['violations']))
    return d

def paired(new,old):
    from scipy.stats import ttest_1samp
    a={r['seed']:r for r in new};b={r['seed']:r for r in old}
    assert set(a)==set(b)==set(e.TEST)
    d={}
    for key in ['total_tons','coal_tons','spoil_tons','swap_count','half_shift_return_count',
                'before_endgame_return_count','swap_arrival_soc_min_pct','unit_example_cost']:
        values=[a[s]['kpi'][key]-b[s]['kpi'][key] for s in e.TEST]
        result=ttest_1samp(values,0) if st.stdev(values)>0 else None
        d[key]=dict(mean_difference=st.mean(values),ci95=ci(values),bootstrap_ci95=bootstrap(values),
                    raw_p=float(result.pvalue) if result else (1. if st.mean(values)==0 else 0.),
                    wins=sum(v>0 for v in values),ties=sum(v==0 for v in values),losses=sum(v<0 for v in values),
                    per_seed=dict(zip(map(str,e.TEST),values)))
    return d

def main():
    e.init();e.freeze()
    new=e.read(e.R/'completed.json')['runs'];assert len(new)==20
    raw=load_baselines()+new
    rows=[enrich(r) for r in raw]
    groups={p:summarize([r for r in rows if r['policy']==p]) for p in ORDER}
    pairs={p:paired([r for r in rows if r['policy']=='ss_ambc_b_chain'],[r for r in rows if r['policy']==p])
           for p in ['ss_ambc_b','alns']}
    # Two primary throughput comparisons only; other intervals descriptive.
    ordered=sorted(pairs,key=lambda p:pairs[p]['total_tons']['raw_p'])
    last=0.
    for i,p in enumerate(ordered):
        last=max(last,min(1,(2-i)*pairs[p]['total_tons']['raw_p']))
        pairs[p]['total_tons']['holm_p']=last
    counts=Counter()
    reasons=Counter()
    wait_followups=Counter()
    for r in new:
        counts.update(r['kpi']['chain_diagnostics'])
        reasons.update(v['reason'] for v in r['kpi']['chain_decisions'] if v['kind']=='return')
        waiting=set()
        for action in r['kpi']['chain_decisions']:
            tid=action['truck']
            if action['kind']=='wait':waiting.add(tid)
            elif tid in waiting:
                wait_followups[action['kind']]+=1;waiting.remove(tid)
    data=dict(groups=groups,paired=pairs,rows=rows,chain_diagnostics_total=dict(counts),return_reasons_total=dict(reasons),
        wait_followup_actions=dict(wait_followups),exploratory=True,unpaired_immediate_mcf=True,new_formal_runs=20,
        baseline_sources_unchanged=all(e.sha(Path(p))==h for p,h in e.read(e.R/'design.json')['sources'].items()))
    e.write(e.R/'analysis.json',data)
    # Machine-readable scalar CSV without any spreadsheet authoring dependency.
    import csv
    with (e.R/'逐次指标.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['policy','seed','audit_passed']+METRICS+['unit_example_cost','elapsed_seconds']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for r in rows:
            writer.writerow(dict(policy=r['policy'],seed=r['seed'],audit_passed=r['audit']['passed'],
                 **{k:r['kpi'].get(k) for k in METRICS+['unit_example_cost']},elapsed_seconds=r['elapsed_seconds']))
    print({p:{k:v for k,v in g.items() if k in ['total_tons','swap_count','half_shift_return_count','swap_arrival_soc_min_pct','audit_passed']} for p,g in groups.items()})
    print({p:dict(total_tons=v['total_tons']) for p,v in pairs.items()})

if __name__=='__main__':main()
