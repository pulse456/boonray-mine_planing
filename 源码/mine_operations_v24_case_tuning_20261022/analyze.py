"""Summarize the bounded search without promoting validation into confirmation."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import statistics as st
import study as s

STAGES=['screen','validate','refine_screen','refine_validate']
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct',
 'swap_count','swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','load_queue_min','dump_queue_min',
 'swap_queue_min','dispatch_hold_min','empty_distance_km','unit_example_cost','mean_return_clock',
 'returns_before900','returns_before1170','late_zero_job_swaps','mean_last_job_clock',
 'mean_batch_size','mean_batch_window_min','decision_time_mean_ms','decision_time_total_ms']


def enriched(row,path,policy):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from joint_fields import SPEC
    assert s.sha(path)==row['replay_sha256']
    assert row.get('parent_model_sha256',row['model_sha256'])==s.ENGINE.table_hash
    z=load(path);assert all(z['scenario'][k]==v for k,v in SPEC.items())
    assert z['scenario']['ideal_execution_guard'] is False
    check=audit_serialized_log(z,s.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert check==row['audit']
    k=dict(row['kpi']);k['unit_example_cost']=s.cost(row)
    returns=z['return_events'];k['mean_return_clock']=st.mean(x['time'] for x in returns)
    for t in [900,1170]:k[f'returns_before{t}']=sum(x['time']<t for x in returns)
    jobs=defaultdict(list);traces=defaultdict(list)
    for e in z['production_events']:jobs[e['truck_id']].append(e['time'])
    for e in z['trace_segments']:traces[e['truck_id']].append(e)
    k['mean_last_job_clock']=st.mean(max(jobs[tid],default=0) for tid in z['initial_trucks'])
    k['late_zero_job_swaps']=0
    for tid,seq in traces.items():
        swaps=sorted((e for e in seq if e['state']=='swapping'),key=lambda e:e['end'])
        for i,e in enumerate(swaps):
            if e['end']<1170:continue
            until=swaps[i+1]['start'] if i+1<len(swaps) else 1260.001
            k['late_zero_job_swaps']+=not any(e['end']-.002<t<until for t in jobs[tid])
    assert k['total_tons']==sum(e['payload_t'] for e in z['production_events'] if e['time']<=1260)
    return dict(seed=row['parameters']['seed'],policy=policy,kpi={key:k.get(key) for key in KEYS},
      passed=check['passed'],audit=check,source_replay=str(path),replay_sha256=row['replay_sha256'],
      trigger=row['kpi'].get('trigger_observations',{}),config=row.get('config',row.get('job',{}).get('config')))


def stats(rows):
    return dict(n=len(rows),audit_passed=sum(r['passed'] for r in rows),
      mean={key:st.mean(r['kpi'][key] for r in rows if r['kpi'][key] is not None)
        for key in KEYS if any(r['kpi'][key] is not None for r in rows)},
      sd_total_tons=st.stdev(r['kpi']['total_tons'] for r in rows),
      worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows),
      trigger_totals={key:sum(r['trigger'].get(key,0) for r in rows) for key in ['d3qn_wait_count','d3qn_clear_count','d3qn_override_count','d3qn_q_count']})


def case_analysis(case):
    s.init(case);d=s.freeze();chosen=s.read(s.R/case/'selection.json')
    stage_rows={stage:s.read(s.R/case/f'{stage}.json')['runs'] for stage in STAGES}
    search={}
    for stage,rows in stage_rows.items():
        by=s.grouped(rows)
        search[stage]={name:dict(n=len(items),mean_tons=st.mean(r['kpi']['total_tons'] for r in items),
          mean_coal=st.mean(r['kpi']['coal_tons'] for r in items),mean_spoil=st.mean(r['kpi']['spoil_tons'] for r in items),
          mean_swaps=st.mean(r['kpi']['swap_count'] for r in items),audits=sum(r['audit']['passed'] for r in items),config=items[0]['config'])
          for name,items in by.items()}
    selected=[r for stage in ['validate','refine_validate'] for r in stage_rows[stage] if r['job']['candidate_id']==chosen['id']]
    assert len(selected)==5
    groups={'case_b':[enriched(r,s.R/r['replay_file'],'case_b') for r in selected]}
    cache=s.read(s.HIST/f'validate/{case}.json')['runs']
    for name in ['alns','ga']:
        items=[r for r in cache if r['label']==name and r['parameters']['seed'] in s.VALID and r['job'].get('config')==d['baseline_configs'][name]]
        assert len(items)==5
        groups[name]=[enriched(r,s.HIST/r['replay_file'],name) for r in items]
    groups['fixed_1min']=[enriched(r,s.R/r['replay_file'],'fixed_1min') for r in s.read(s.R/case/'baseline_validation.json')['runs']]
    summary={m:stats(items) for m,items in groups.items()}
    # Inspect the worst exploratory parameter configuration, without adding runs.
    worst=min(search['screen'],key=lambda name:search['screen'][name]['mean_tons'])
    bad=[r for r in stage_rows['screen'] if r['job']['candidate_id']==worst]
    bad_rows=[enriched(r,s.R/r['replay_file'],'diagnostic_worst') for r in bad]
    original=[r for r in stage_rows['screen'] if r['job']['candidate_id']=='I00']
    orig_rows=[enriched(r,s.R/r['replay_file'],'original_explore') for r in original]
    contrast={}
    for name in ['alns','ga','fixed_1min']:
        index={r['seed']:r for r in groups[name]}
        contrast[name]={key:st.mean(r['kpi'][key]-index[r['seed']]['kpi'][key] for r in groups['case_b'])
          for key in ['total_tons','coal_tons','spoil_tons','unit_example_cost','swap_arrival_soc_min_pct']}
    out=dict(case=case,selection=chosen,search=search,validation_groups=groups,validation_summary=summary,
      validation_mean_differences=contrast,selection_bias_warning=True,validation_significance_claims=False,
      worst_explore=dict(id=worst,summary=stats(bad_rows),rows=bad_rows),
      original_explore=dict(summary=stats(orig_rows),rows=orig_rows),
      historical_validation_unchanged=s.sha(s.HIST/f'validate/{case}.json')==d['historical_validation_sha256'])
    assert out['historical_validation_unchanged'];s.write(s.R/case/'analysis.json',out)
    print(dict(case=case,selected=chosen['id'],mean_tons=chosen['mean_tons'],gate=chosen['formal_gate_passed']),flush=True)
    return out


def main():
    cases={}
    for case in ['mixed','spoil']:
        with ProcessPoolExecutor(max_workers=1) as pool:cases[case]=pool.submit(case_analysis,case).result()
    rows=[s.read(p) for p in (s.R/'runs').glob('*.json')]
    assert len(rows)==194
    for row in rows:assert s.sha(s.R/row['replay_file'])==row['replay_sha256']
    # With a failed shared gate, no fresh test results may have been generated.
    assert not (s.R/'formal_freeze.json').exists(),'This analysis is the validation-screen branch, not a formal test report'
    assert not any((s.R/case/'formal.json').exists() for case in cases)
    data=dict(cases=cases,new_full_shift_runs=192,engineering_short_runs=2,reused_validation_runs=20,
      all_new_audits_passed=sum(r['audit']['passed'] for r in rows)==194,
      formal_gate_passed=False,new_test_seeds_unopened=True,neural_training_runs=0,
      analysis_sha256=s.sha(Path(__file__)),scientific_source_unchanged=True,
      stage_counts={stage:sum(r['job']['stage']==stage for r in rows) for stage in {r['job']['stage'] for r in rows}})
    s.write(s.R/'analysis.json',data)


if __name__=='__main__':main()
