"""Read-only scientific comparison after per-case parameter freeze."""
from collections import defaultdict,Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse,copy,json,math,statistics as st,sys
import numpy as np
from scipy.stats import t,ttest_rel
import study as s

METRICS=['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct',
 'swap_count','swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
 'load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','empty_distance_km',
 'empty_distance_ratio','unit_example_cost','returns_before1170','mean_return_clock','late_zero_job_swaps',
 'decision_time_total_ms','decision_time_mean_ms','decision_time_p95_ms','batch_count','mean_batch_size','mean_batch_window_min']
METRICS+=['total_example_cost','energy_example_cost','swap_example_cost','empty_km_per_kt','swaps_per_kt','wait_min_per_trip']
METRICS+=['charging_minutes_mean','charging_slot_utilization_pct']
METRICS+=['post_assignment_repairs','return_deadline_forced_clears']
METHODS=['new','alns','ga','fixed_1min','ss_ambc_b']

def mean(values):return st.mean(values) if values else None
def stats(rows):
    k={key:[r['kpi'][key] for r in rows if r['kpi'].get(key) is not None] for key in METRICS}
    low=k['swap_arrival_soc_min_pct']
    return dict(n=len(rows),audits=sum(r['audit']['passed'] for r in rows),
      mean={key:mean(v) for key,v in k.items()},sd={key:st.stdev(v) if len(v)>1 else 0 for key,v in k.items() if v},
      min_arrival_distribution=dict(mean=mean(low),minimum=min(low) if low else None,
        q05=float(np.quantile(low,.05)) if low else None,median=float(np.median(low)) if low else None,
        q95=float(np.quantile(low,.95)) if low else None),
      trigger_totals={key:sum(r.get('trigger',{}).get(key,0) for r in rows) for key in
        ['d3qn_wait_count','d3qn_clear_count','d3qn_override_count','d3qn_q_count']},
      component_means={key:mean([r.get('components',{}).get(key) for r in rows if r.get('components',{}).get(key) is not None])
        for key in ['candidate_options','persistent_intents_published','batches_with_other_vehicle_intents',
                    'exchange_evaluations','exchange_accepted','productive_commitments_after_swap']})

def paired(new,baseline,key):
    index={r['seed']:r for r in baseline}
    assert {r['seed'] for r in new}==set(s.TEST)==set(index)
    a=[r['kpi'].get(key) for r in new];b=[index[r['seed']]['kpi'].get(key) for r in new]
    if any(v is None for v in a+b):return None
    dif=np.array(a)-np.array(b);m=float(np.mean(dif));se=float(np.std(dif,ddof=1)/math.sqrt(len(dif)))
    critical=float(t.ppf(.975,len(dif)-1));p=float(ttest_rel(a,b).pvalue) if np.any(dif) else 1.
    if math.isnan(p):p=0. if np.any(dif) else 1.
    return dict(n=len(dif),difference=m,ci95=[m-critical*se,m+critical*se],
      percent=100*m/mean(b) if mean(b) else None,p_two_sided=p,
      positive_pairs=int(np.sum(dif>0)),zero_pairs=int(np.sum(dif==0)),negative_pairs=int(np.sum(dif<0)))

def enrich(row,replay,method):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    assert s.sha(replay)==row['replay_sha256'],replay
    log=load(replay)
    from joint_fields import SPEC
    assert row['joint_noise_spec']==SPEC
    assert all(log['scenario'].get(k)==v for k,v in SPEC.items())
    assert log['scenario']['ideal_execution_guard'] is False
    if method=='new':
        audit=audit_serialized_log(log,s.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert audit==row['audit']
    else:
        # Frozen source/replay hashes and identical physical model identify the
        # archived audit. Reusing it is not another baseline execution/test.
        audit=row['audit']
    k=copy.deepcopy(row['kpi']);k['unit_example_cost']=s.unit_cost(row)
    k['total_example_cost']=k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count']
    k['energy_example_cost']=k['equivalent_energy_kwh_assumed'];k['swap_example_cost']=20*k['swap_count']
    k['empty_km_per_kt']=1000*k['empty_distance_km']/max(1,k['total_tons'])
    k['swaps_per_kt']=1000*k['swap_count']/max(1,k['total_tons'])
    k['wait_min_per_trip']=sum(k[x] for x in ['load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min'])/max(1,k['completed_trips'])
    returns=log['return_events'];k['returns_before1170']=sum(e['time']<1170 for e in returns)
    k['mean_return_clock']=mean([e['time'] for e in returns])
    production=defaultdict(list);swaps=defaultdict(list)
    for e in log['production_events']:production[e['truck_id']].append(e['time'])
    for e in log['trace_segments']:
        if e['state']=='swapping':swaps[e['truck_id']].append(e['end'])
    zero=0
    for tid,ends in swaps.items():
        ends.sort()
        for i,at in enumerate(ends):
            if at<1170:continue
            until=ends[i+1] if i+1<len(ends) else 1260.001
            zero+=not any(at-.002<x<until for x in production[tid])
    k['late_zero_job_swaps']=zero
    assert k['total_tons']==sum(e['payload_t'] for e in log['production_events'] if e['time']<=1260)
    return dict(seed=row['parameters']['seed'],method=method,audit=audit,
      kpi={key:k.get(key) for key in METRICS},trigger=row['kpi'].get('trigger_observations',{}),
      components=row['kpi'].get('chain_diagnostics',{}),
      source_replay=str(replay),replay_sha256=row['replay_sha256'])

def case_analysis(case):
    s.init(case)
    selection=s.read(s.R/case/'selection.json');formal=s.read(s.R/case/'formal.json')['runs']
    assert len(formal)==20 and sorted(r['parameters']['seed'] for r in formal)==s.TEST
    assert s.read(s.R/case/'formal_freeze.json')['selection_sha256']==s.sha(s.R/case/'selection.json')
    groups={'new':[enrich(r,s.R/r['replay_file'],'new') for r in formal]}
    protocol=s.read(s.PROTO/'protocol.json')
    archive=next(x for x in protocol['source_archives'] if x['case']==case)
    assert s.sha(archive['path'])==archive['sha256']
    baseline_root=Path(archive['path']).parent.parent;old=s.read(archive['path'])['runs']
    cache_path=s.R/f'baseline_metrics_{case}.json'
    cached=s.read(cache_path) if cache_path.exists() else None
    if cached:
        assert cached['source_sha256']==archive['sha256'] and cached['physical_model_sha256']==s.ENGINE.table_hash
        assert cached['metric_keys']==METRICS
    for method in METHODS[1:]:
        rows=[r for r in old if r['label']==method]
        assert len(rows)==20 and {r['parent_model_sha256'] for r in rows}=={s.ENGINE.table_hash}
        if cached:
            groups[method]=cached['groups'][method]
            assert sorted(r['seed'] for r in groups[method])==s.TEST
            byseed={r['parameters']['seed']:r for r in rows}
            assert all(r['replay_sha256']==byseed[r['seed']]['replay_sha256'] for r in groups[method])
        else:groups[method]=[enrich(r,baseline_root/r['replay_file'],method) for r in rows]
    summary={m:stats(rows) for m,rows in groups.items()}
    comparisons={m:{key:paired(groups['new'],groups[m],key) for key in
      ['total_tons','coal_tons','spoil_tons','unit_example_cost','empty_distance_km','swap_count','swap_arrival_soc_min_pct']}
      for m in METHODS[1:]}
    stages={name:s.read(s.R/case/f'{name}.json')['runs'] for name in ['screen','validation']}
    tuning={}
    for stage,rows in stages.items():
        by=defaultdict(list)
        for r in rows:by[r['job']['candidate_id']].append(r)
        tuning[stage]={cid:dict(n=len(items),tons=mean([r['kpi']['total_tons'] for r in items]),
          coal=mean([r['kpi']['coal_tons'] for r in items]),spoil=mean([r['kpi']['spoil_tons'] for r in items]),
          swaps=mean([r['kpi']['swap_count'] for r in items]),audits=sum(r['audit']['passed'] for r in items),
          unit_cost=mean([s.unit_cost(r) for r in items]),reused=sum(r.get('reused_existing_newmethod_candidate',False) for r in items)) for cid,items in by.items()}
    # Retain the stronger, previously developed R14 as a transparent supplementary reference.
    thesis=s.DEST.parent
    rp=(thesis/'煤剥混合生产优先与任务延续改进_20261022/实验归档/r14/completed.json' if case=='mixed'
       else thesis/'R14冻结参数全剥离直接验证_20261022/实验归档/completed.json')
    prior=s.read(rp)['runs']
    older=dict(n=len(prior),total_tons=mean([r['kpi']['total_tons'] for r in prior]),
      coal_tons=mean([r['kpi']['coal_tons'] for r in prior]),spoil_tons=mean([r['kpi']['spoil_tons'] for r in prior]),
      unit_example_cost=mean([s.unit_cost(r) for r in prior]),audits=sum(r['audit']['passed'] for r in prior),source=str(rp))
    result=dict(case=case,selection=selection,tuning=tuning,groups=groups,summary=summary,comparisons=comparisons,
      prior_r14=older,baseline_source=archive,formal_selection_frozen=True)
    s.write(s.R/case/'analysis.json',result);return result

def main():
    cases={}
    for case in ['mixed','spoil']:
        with ProcessPoolExecutor(max_workers=1) as pool:cases[case]=pool.submit(case_analysis,case).result()
    tests=[]
    for case in cases:
        for method in ['alns','ga','fixed_1min']:tests.append((case,method,cases[case]['comparisons'][method]['total_tons']['p_two_sided']))
    tests.sort(key=lambda x:x[2]);last=0.
    for i,(case,method,p) in enumerate(tests):
        adjusted=max(last,min(1,(len(tests)-i)*p));last=adjusted
        cases[case]['comparisons'][method]['total_tons'].update(p_holm=adjusted,holm_family_size=len(tests))
    records=[]
    for case in cases:
        for stage in ['engineering','screen','validation','formal']:
            records+=s.read(s.R/case/f'{stage}.json')['runs']
    new=[r for r in records if not r.get('reused_existing_newmethod_candidate',False)]
    result=dict(schema='case-refine-final-analysis.v1',cases=cases,
      new_full_shift_runs=sum(r['parameters']['shift_min']==1260 for r in new),
      new_short_engineering_runs=sum(r['parameters']['shift_min']!=1260 for r in new),
      reused_candidate_runs=len(records)-len(new),new_formal_runs=40,baseline_new_runs=0,
      all_new_audits_passed=all(r['audit']['passed'] for r in new),
      neural_training_runs=0,test_seed_inference='reused previously viewed fixed20 comparison',
      formal_seeds=s.TEST,permanent_cleanup=s.read(s.PROTO/'permanent_cleanup.json'),
      source_hashes={str(p):s.sha(p) for p in [s.W/'study.py',s.W/'tuned_dispatch.py',s.W/'analyze.py']})
    for case in cases:
        newmeans=cases[case]['summary']['new']['mean']
        result['cases'][case]['economic_guard']={method:dict(
          coal_noninferior_descriptive=newmeans['coal_tons']>=cases[case]['summary'][method]['mean']['coal_tons'],
          spoil_noninferior_descriptive=newmeans['spoil_tons']>=cases[case]['summary'][method]['mean']['spoil_tons'],
          cost_lower=newmeans['unit_example_cost']<cases[case]['summary'][method]['mean']['unit_example_cost'])
          for method in ['alns','ga','fixed_1min']}
    s.write(s.R/'analysis.json',result)
    print(json.dumps(dict(new_full_runs=result['new_full_shift_runs'],baseline_runs=0,
      results={case:{m:cases[case]['summary'][m]['mean']['total_tons'] for m in METHODS} for case in cases}),ensure_ascii=False))

if __name__=='__main__':main()
