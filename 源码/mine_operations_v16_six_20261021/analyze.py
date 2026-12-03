"""Fresh replay verification and predeclared paired comparisons."""
from concurrent.futures import ProcessPoolExecutor
from collections import Counter,defaultdict
import math
import statistics as st
import study as s

NAMES={'basic':'Basic','fixed_1min':'固定1 min MCF','ss_ambc_b':'SS-AMBC-B','alns':'ALNS','ga':'GA','vns':'VNS'}


def verify_case(case):
    s.init(case)
    from replay_io import load
    from joint_fields import SPEC,route_factor,service_factor
    from src.independent_audit import audit_serialized_log
    import numpy as np
    import frozen_engine
    dump_material={d['id']:d['material'] for d in frozen_engine.legacy.RESOURCE_LAYOUT['dumps']}
    rows=s.read(s.R/'formal'/f'{case}.json')['runs']
    selected=s.read(s.R/'formal_selection'/f'{case}.json')['selected']
    checked=[]
    for r in rows:
        assert r['job']['stage']=='formal' and r['job']['policy']==r['label']
        assert r['job']['seed']==r['parameters']['seed']
        assert [r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
        assert r['parameters']['shift_min']==1260 and r['parameters']['seed'] in s.TEST
        assert abs(r['kpi']['total_tons']-r['kpi']['coal_tons']-r['kpi']['spoil_tons'])<1e-6
        assert s.digest(r['parameters'])==r['parameters_sha256']
        path=s.R/r['replay_file'];assert s.sha(path)==r['replay_sha256']
        log=load(path);sc=log['scenario']
        assert all(sc[k]==v for k,v in SPEC.items())
        audit=audit_serialized_log(log,s.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert audit==r['audit']
        arrival_soc=[event['soc_pct'] for event in log['swap_arrival_events']]
        assert r['kpi']['swap_arrival_count']==len(arrival_soc)
        for metric,value in {
            'swap_arrival_soc_min_pct':min(arrival_soc) if arrival_soc else None,
            'swap_arrival_soc_mean_pct':st.mean(arrival_soc) if arrival_soc else None,
            'swap_arrival_soc_p05_pct':float(np.quantile(arrival_soc,.05)) if arrival_soc else None,
        }.items():
            assert (value is None and r['kpi'][metric] is None) or abs(value-r['kpi'][metric])<1e-9
        for charge in log['charging_events']:
            assert charge['reference_soc_pct']==0 and charge['reference_minutes']==75
            soc=max(0,min(100,charge['arrival_soc_pct']))
            assert abs(charge['charge_minutes']-75*(1-soc/100))<1e-8
            assert abs(charge['ready_at']-charge['charge_start']-charge['charge_minutes'])<1e-8
        if r['label'] in s.ALGORITHMS:
            assert r['kpi']['mcf_solver_calls']==0 and r['kpi']['meta_evaluations']>0
            assert r['parameters']['meta_config']==selected[r['label']]['config']
            assert r['parameters']['meta_config']['evaluation_budget']==512
        if r['label']=='fixed_1min':
            expected=dict(s.ENGINE.fixed,batch_window_min=1.,max_batch_size=20)
            assert r['parameters']['policy_config_sha256']==frozen_engine.hash_payload(expected)
        if r['label']=='ss_ambc_b':
            expected=dict(s.ENGINE.d3qn)
            expected.update(s.read(s.PARENT/'results/selection.json')[case]['ss_d3qn_b']['config'])
            assert r['parameters']['policy_config_sha256']==frozen_engine.hash_payload(expected)
        travel=services=0
        for seg in log['trace_segments']:
            state=seg['state']
            if state in ['to_loader','loaded_haul','to_swap','returning']:
                route=s.ENGINE.network.shortest_route(seg['from'],seg['to'],seg['truck_type'],'loaded' if state=='loaded_haul' else 'empty')
                depart=seg['travel_departure_min']
                point=route.travel_time_min*route_factor(sc['joint_seed'],route,'forecast_travel',sc,depart)
                actual=route.travel_time_min*route_factor(sc['joint_seed'],route,'execution_travel',sc,depart)
                assert abs(seg['forecast_travel_time_min']-point)<1e-6
                assert abs(seg['end']-seg['start']-actual)<.0011
                travel+=1
            if 'service_ordinal' in seg:
                kind={'loading':'loading','dumping':'unloading','swapping':'swapping'}[state]
                factor=service_factor(sc['joint_seed'],kind,seg['target_id'],seg['service_ordinal'],.1)
                if kind=='loading':base=sc['service_baselines'][seg['target_id']]
                elif kind=='swapping':base=6.
                else:
                    material=dump_material[seg['target_id']]
                    base=(3. if material=='coal' else 2.3)*sc['dump_time_factor']
                if base is not None:assert abs(seg['end']-seg['start']-base*factor)<.0011
                services+=1
        events=log['return_events']
        jobs=sorted(r['kpi']['shovel_jobs'].values(),reverse=True)
        checked.append({'case':case,'policy':r['label'],'seed':r['parameters']['seed'],'passed':audit['passed'],
          'travel_records':travel,'service_records':services,'violations':audit['violations'],
          'arrival_records':len(arrival_soc),'charging_records':len(log['charging_events']),
          'before_half_shift':sum(e['time']<630 for e in events),
          'returned':len(events),'mean_return_clock_min':st.mean(e['time'] for e in events) if events else None,
          'top2_shovel_jobs_pct':100*sum(jobs[:2])/max(1,sum(jobs))})
    return checked


def ci(values):
    from scipy.stats import t
    if not values:return None
    mean=st.mean(values)
    half=float(t.ppf(.975,len(values)-1))*st.stdev(values)/math.sqrt(len(values)) if len(values)>1 else 0.
    return [mean-half,mean+half]


def group(rows):
    metrics=['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct',
      'load_queue_min','dump_queue_min','swap_queue_min','truck_queue_min','dispatch_hold_min',
      'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
      'swap_arrival_count','swap_count','batch_count','meta_evaluations','meta_improvements',
      'post_assignment_repairs','equivalent_energy_kwh_assumed','charging_slot_utilization_pct',
      'decision_time_total_ms','decision_time_mean_ms','decision_time_p95_ms',
      'mcf_solver_calls','meta_budget_exhausted_batches','meta_repair_operations',
      'mean_batch_size','mean_batch_window_min','truck_productive_utilization_pct']
    out={'n':len(rows),'audit_passed':sum(r['audit']['passed'] for r in rows)}
    for key in metrics:
        values=[r['kpi'][key] for r in rows if r['kpi'].get(key) is not None]
        out[key]=st.mean(values) if values else None
    out['tons_ci95']=ci([r['kpi']['total_tons'] for r in rows])
    out['tons_sd']=st.stdev(r['kpi']['total_tons'] for r in rows)
    out['unit_example_cost']=st.mean(s.cost(r)/max(1,r['kpi']['total_tons']) for r in rows)
    out['queue_min_per_trip']=st.mean(r['kpi']['truck_queue_min']/max(1,r['kpi']['completed_trips']) for r in rows)
    out['worst_arrival_soc_pct']=min((r['kpi']['swap_arrival_soc_min_pct'] for r in rows if r['kpi']['swap_arrival_soc_min_pct'] is not None),default=None)
    out['mean_run_seconds']=st.mean(r['elapsed_seconds'] for r in rows)
    out['mean_search_seconds']=st.mean(sum(d.get('elapsed_seconds',0) for d in r['kpi'].get('meta_search_diagnostics',[])) for r in rows) if rows[0]['label'] in s.ALGORITHMS else None
    out['mean_recorded_decision_seconds']=out['decision_time_total_ms']/1000
    out['arrival_min_ci95']=ci([r['kpi']['swap_arrival_soc_min_pct'] for r in rows if r['kpi'].get('swap_arrival_soc_min_pct') is not None])
    out['failure_kinds']=dict(Counter(v['kind'] for r in rows for v in r['audit']['violations']))
    return out


def comparison(left,right):
    from scipy.stats import ttest_1samp
    lm={r['parameters']['seed']:r for r in left};rm={r['parameters']['seed']:r for r in right}
    assert set(lm)==set(rm)==set(s.TEST)
    differences=[lm[k]['kpi']['total_tons']-rm[k]['kpi']['total_tons'] for k in s.TEST]
    sd=st.stdev(differences)
    p=float(ttest_1samp(differences,0).pvalue) if sd else (1. if st.mean(differences)==0 else 0.)
    return {'mean_difference_t':st.mean(differences),'ci95_t':ci(differences),'raw_p':p,
      'relative_difference_pct':100*(st.mean(r['kpi']['total_tons'] for r in left)/st.mean(r['kpi']['total_tons'] for r in right)-1),
      'wins':sum(v>0 for v in differences),'ties':sum(v==0 for v in differences),'losses':sum(v<0 for v in differences),
      'per_seed':dict(zip(s.TEST,differences))}


def main():
    import importlib.metadata
    import platform
    import os
    cpu=platform.processor()
    if os.name=='nt':
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            cpu=winreg.QueryValueEx(key,'ProcessorNameString')[0].strip()
    s.write(s.R/'environment.json',{'python':platform.python_version(),'platform':platform.platform(),
        'cpu':cpu,'logical_processors':os.cpu_count(),'study_worker_processes':6,
        'packages':{p:importlib.metadata.version(p) for p in ['numpy','scipy','ortools','matplotlib']}})
    design=s.read(s.R/'design.json')
    assert all(s.sha(s.W/name)==value for name,value in design['sources'].items())
    assert all(s.sha(s.PARENT/name)==value for name,value in design['parent_files'].items())
    assert all(s.sha(s.PARENT/name)==value for name,value in design['parent_assets'].items())
    assert s.sha(s.PARENT/'results/selection.json')==design['parent_selection_sha256']
    assert not set(s.TEST)&set(s.EXPLORE+s.VALID)
    freeze=s.read(s.R/'formal_freeze.json')
    assert all(s.sha(s.R/'formal_selection'/f'{case}.json')==freeze[case] for case in ['mixed','spoil'])
    amendment=s.read(s.R/'budget_amendment.json')
    assert amendment['formal_evaluations_per_batch']==512
    assert amendment['formal_tests_opened_at_amendment'] is False
    assert amendment['original_design_sha256']==s.sha(s.R/'design.json')
    assert s.sha(s.W/'uniform512.py')==amendment['driver_sha256']
    for case in ['mixed','spoil']:
        selected=s.read(s.R/'formal_selection'/f'{case}.json')
        assert selected['original_selection_sha256']==s.sha(s.R/'selection'/f'{case}.json')
        assert selected['budget_amendment_sha256']==s.sha(s.R/'budget_amendment.json')
    with ProcessPoolExecutor(max_workers=1) as p1,ProcessPoolExecutor(max_workers=1) as p2:
        futures=[p1.submit(verify_case,'mixed'),p2.submit(verify_case,'spoil')]
        verification=[r for f in futures for r in f.result()]
    cases={};tests=[]
    for case in ['mixed','spoil']:
        rows=s.read(s.R/'formal'/f'{case}.json')['runs'];assert len(rows)==120
        data={a:[r for r in rows if r['label']==a] for a in s.POLICIES}
        assert all(len(v)==20 for v in data.values())
        pairs={}
        for left,right in [('ss_ambc_b',a) for a in s.POLICIES if a!='ss_ambc_b']+[(a,'basic') for a in s.ALGORITHMS]:
            pair=comparison(data[left],data[right]);key=f'{left}_vs_{right}';pairs[key]=pair;tests.append(pair)
        behavior={a:[v for v in verification if v['case']==case and v['policy']==a] for a in s.POLICIES}
        cases[case]={'groups':{a:group(rr) for a,rr in data.items()},'comparisons':pairs,'behavior':behavior,
                     'selection':s.read(s.R/'formal_selection'/f'{case}.json')}
    adjusted=0.
    for i,result in enumerate(sorted(tests,key=lambda r:r['raw_p'])):
        adjusted=max(adjusted,min(1.,(len(tests)-i)*result['raw_p']))
        result['holm_p']=adjusted
    output={'cases':cases,'test_runs':240,'verification':{'runs':len(verification),
      'audit_passed':sum(v['passed'] for v in verification),'travel_records':sum(v['travel_records'] for v in verification),
      'service_records':sum(v['service_records'] for v in verification),
      'arrival_records':sum(v['arrival_records'] for v in verification),
      'charging_records':sum(v['charging_records'] for v in verification),'parents_unchanged':True},
      'holm_family':'16 predeclared throughput comparisons across both maps','ci':'pointwise paired Student t95%; Holm applies to p values, not these intervals'}
    s.write(s.R/'verification.json',verification);s.write(s.R/'analysis.json',output)
    # Scientific plots use the established experiment environment. Word itself
    # is authored separately with the bundled document runtime.
    from build_report import plots
    plots(output)
    print(output['verification'],flush=True)


if __name__=='__main__':main()
