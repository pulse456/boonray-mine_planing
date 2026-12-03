"""Audit all 160 replays and estimate paired simple effects and interaction."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json, math, statistics as st
import study as s

METHODS=['M00','M10','M01','M11']
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct',
 'load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','swap_count',
 'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
 'empty_distance_km','loaded_distance_km','equivalent_kwh_per_t','unit_example_cost',
 'batch_count','mean_batch_size','mean_batch_window_min','decision_time_mean_ms',
 'decision_time_total_ms','decision_time_p95_ms','clock_decisions','post_assignment_repairs',
 'return_clock_mean','returns_before1050','returns_before1170','returns_before1200',
 'last_job_clock_mean','late_swaps','late_zero_job_swaps','d3qn_wait_count','d3qn_clear_count']


def interval(values):
    from scipy.stats import t
    mu=st.mean(values); sd=st.stdev(values) if len(values)>1 else 0.
    half=float(t.ppf(.975,len(values)-1))*sd/math.sqrt(len(values)) if sd else 0.
    return dict(mean=mu,sd=sd,ci95=[mu-half,mu+half])


def effect(values):
    from scipy.stats import ttest_1samp
    out=interval(values)
    out.update(positive=sum(v>1e-9 for v in values),negative=sum(v< -1e-9 for v in values),equal=sum(abs(v)<=1e-9 for v in values),
      p_two_sided=float(ttest_1samp(values,0).pvalue) if out['sd'] else (1. if abs(out['mean'])<1e-9 else 0.))
    return out


def enrich(row,method,path):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from joint_fields import SPEC
    assert row['model_sha256']==s.ENGINE.table_hash
    assert s.sha(path)==row['replay_sha256']
    z=load(path);assert all(z['scenario'][k]==v for k,v in SPEC.items())
    assert z['scenario']['ideal_execution_guard'] is False
    audit=audit_serialized_log(z,s.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    k=dict(row['kpi']); p=row['parameters']
    assert k['total_tons']==sum(e['payload_t'] for e in z['production_events'] if e['time']<=1260)
    if s.CASE=='spoil': assert k['coal_tons']==0
    arrivals=[e['soc_pct'] for e in z['swap_arrival_events']]
    assert abs(min(arrivals)-k['swap_arrival_soc_min_pct'])<1e-8
    assert abs(st.mean(arrivals)-k['swap_arrival_soc_mean_pct'])<1e-8
    for e in z['charging_events']:
        assert abs(e['charge_minutes']-75*(1-max(0,min(100,e['arrival_soc_pct']))/100))<1e-8
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/k['total_tons']
    returns=z['return_events'];k['return_clock_mean']=st.mean(e['time'] for e in returns)
    for t in [1050,1170,1200]:k[f'returns_before{t}']=sum(e['time']<t for e in returns)
    jobs=defaultdict(list); traces=defaultdict(list)
    for e in z['production_events']:jobs[e['truck_id']].append(e['time'])
    for e in z['trace_segments']:traces[e['truck_id']].append(e)
    k['last_job_clock_mean']=st.mean(max(jobs[e['truck_id']],default=0) for e in returns)
    k['late_swaps']=0;k['late_zero_job_swaps']=0
    for tid,seq in traces.items():
        swaps=sorted((e for e in seq if e['state']=='swapping'),key=lambda e:e['end'])
        for i,e in enumerate(swaps):
            if e['end']<1170:continue
            until=swaps[i+1]['start'] if i+1<len(swaps) else 1260.001
            k['late_swaps']+=1;k['late_zero_job_swaps']+=not any(e['end']-.002<t<until for t in jobs[tid])
    return dict(case=s.CASE,method=method,seed=p['seed'],kpi={key:k.get(key) for key in KEYS},
      passed=audit['passed'],audit=audit,elapsed_seconds=row['elapsed_seconds'],
      source_replay=str(path),replay_sha256=row['replay_sha256'],
      trajectory_sha256=s.digest({key:z[key] for key in ['trace_segments','production_events','reservations','swap_events','return_events','charging_events']}),
      cumulative_tons={str(t):sum(e['payload_t'] for e in z['production_events'] if e['time']<=t) for t in [0,210,420,630,840,1050,1170,1260]},
      shovel_jobs=k['shovel_jobs'],diagnostics=k.get('ablation_diagnostics',{}),
      price_diagnostics=k.get('b_price_diagnostics',k.get('price_diagnostics',{})))


def case_analysis(case):
    s.init(case);d=s.contract()
    archived=s.baseline(case);rows=[]
    for row in archived:
        method='M00' if row['label']=='immediate_mcf' else 'M11'
        rows.append(enrich(row,method,s.PARENT/row['replay_file']))
    paths=sorted((s.R/case/'formal').glob('*.json'));assert len(paths)==40,'All 40 new case runs required'
    for path in paths:
        row=s.read(path);assert row['design_sha256']==s.sha(s.R/case/'design.json')
        cfg=row['effective_ablation_config'];expected=dict(d['config'])
        if row['label']=='M10':expected.update(alpha=0.,beta=0.)
        assert cfg==expected
        rows.append(enrich(row,row['label'],s.R/row['replay_file']))
    groups={m:sorted([r for r in rows if r['method']==m],key=lambda r:r['seed']) for m in METHODS}
    summary={}
    for m,items in groups.items():
        assert [r['seed'] for r in items]==s.SEEDS
        summary[m]=dict(n=len(items),audit_passed=sum(r['passed'] for r in items),
          metrics={key:interval([r['kpi'][key] for r in items if r['kpi'][key] is not None]) for key in KEYS if any(r['kpi'][key] is not None for r in items)},
          worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in items),
          cumulative_tons={t:st.mean(r['cumulative_tons'][t] for r in items) for t in items[0]['cumulative_tons']},
          shovel_jobs={sid:st.mean(r['shovel_jobs'].get(sid,0) for r in items) for sid in items[0]['shovel_jobs']},
          diagnostics={key:st.mean(r['diagnostics'].get(key,0) for r in items) for key in set().union(*(r['diagnostics'] for r in items))})
    idx={m:{r['seed']:r for r in items} for m,items in groups.items()}
    contrasts={
      'trigger_without_price':{'M10':1,'M00':-1},
      'trigger_with_price':{'M11':1,'M01':-1},
      'price_without_trigger':{'M01':1,'M00':-1},
      'price_with_trigger':{'M11':1,'M10':-1},
      'interaction':{'M11':1,'M10':-1,'M01':-1,'M00':1},
      'full_vs_immediate':{'M11':1,'M00':-1},
      'shapley_trigger':{'M10':.5,'M00':-.5,'M11':.5,'M01':-.5},
      'shapley_price':{'M01':.5,'M00':-.5,'M11':.5,'M10':-.5}}
    comparisons={name:{key:effect([sum(weight*idx[m][seed]['kpi'][key] for m,weight in weights.items()) for seed in s.SEEDS])
      for key in ['total_tons','coal_tons','spoil_tons','unit_example_cost','swap_count','swap_arrival_soc_min_pct','empty_distance_km','dump_queue_min','return_clock_mean']}
      for name,weights in contrasts.items()}
    fingerprints={a+'_'+b:[seed for seed in s.SEEDS if idx[a][seed]['trajectory_sha256']==idx[b][seed]['trajectory_sha256']]
      for a,b in [('M10','M00'),('M11','M01')]}
    out=dict(case=case,summary=summary,effects=comparisons,rows=groups,identical_trajectories=fingerprints,
      design_sha256=s.sha(s.R/case/'design.json'),all_80_audited=True,baseline_unchanged=s.sha(s.PARENT/f'results/confirmation/{case}/completed.json')==d['baseline_sha256'])
    assert out['baseline_unchanged'];s.write(s.R/case/'analysis.json',out)
    print(json.dumps(dict(case=case,complete=True,tons={m:summary[m]['metrics']['total_tons']['mean'] for m in METHODS},identical=fingerprints)),flush=True)
    return out


def main():
    data={}
    for case in ['mixed','spoil']:
        with ProcessPoolExecutor(max_workers=1) as pool:data[case]=pool.submit(case_analysis,case).result()
    names=['trigger_without_price','trigger_with_price','price_without_trigger','price_with_trigger','interaction']
    tests=sorted([(case,name,data[case]['effects'][name]['total_tons']['p_two_sided']) for case in data for name in names],key=lambda v:v[2])
    prev=0.
    for i,(case,name,p) in enumerate(tests):
        prev=max(prev,min(1.,(len(tests)-i)*p));data[case]['effects'][name]['total_tons']['holm_p_10_tests']=prev
    s.write(s.R/'analysis.json',dict(cases=data,new_runs=80,reused_runs=80,total=160,
      training_runs=0,analysis_sha256=s.sha(Path(__file__)),primary_test_count=10,
      inference='Frozen-policy deployment ablation on previously used paired seeds; not fresh confirmatory optimization'))


if __name__=='__main__':main()
