"""Read-only scientific diagnosis of frozen results; does not rerun simulation."""
from pathlib import Path
import json, sys, statistics
from collections import Counter, defaultdict
from replay_io import load

W=Path(__file__).resolve().parent
R=W.parent

def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def mean(a):return statistics.mean(a) if a else None
def dist(a):return {'mean':mean(a),'min':min(a) if a else None,'max':max(a) if a else None}

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    new=read(W/'results/operating_experiments.json')
    old=read(R/'operations_rebuild_20261014/results/operating_experiments.json')
    print('OLD_SCHEMA', {k:type(v).__name__ for k,v in old.items()})
    print('OLD_RUN_KEYS',list(old.get('runs',[{}])[0]))
    metrics=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','batch_count','equivalent_kwh_per_t','empty_distance_ratio','minimum_soc_pct','unreturned_trucks','hard_constraint_violations','post_assignment_repairs']
    report={'comparisons':{},'failure_diagnosis':{}}
    for label,data in [('old',old),('new',new)]:
        print('SCENARIOS',label,list(data.get('summaries',{})))
        reduced={}
        for name,policies in data.get('summaries',{}).items():
            reduced[name]={}
            for policy,s in policies.items():
                if policy.startswith('paired'):continue
                m=s.get('metrics',{})
                reduced[name][policy]={'n':s.get('runs'), 'audit':s.get('audit_passed_count'),**{k:m[k]['mean'] for k in metrics if k in m}}
        report['comparisons'][label]=reduced
        print('BASE',label,json.dumps(reduced.get('base',{}),ensure_ascii=False))
        print('RESOURCE_TOTALS',label,json.dumps({n:{p:[s.get('total_tons'),s.get('coal_tons'),s.get('spoil_tons'),s.get('audit'),s.get('equivalent_kwh_per_t')] for p,s in pp.items()} for n,pp in reduced.items()},ensure_ascii=False))
    rows=[r for r in new['runs'] if r['scenario_id']=='planned_energy_factor_0.9']
    for policy in ['fixed_0p050','ss_ambc']:
        pp=[r for r in rows if r['parameters']['policy']==policy]
        kinds=Counter();reasons=Counter();shortfalls=Counter();times=[];socs=[];notreturned=[];events=[]
        negative_segments=Counter();shortfall_magnitudes=defaultdict(list);ratio_errors=[];sample=None;fail_summaries=[]
        for r in pp:
            kinds.update(v['kind'] for v in r['audit']['violations'])
            shortfalls.update(v['margin'] for v in r['audit']['violations'] if v['kind']=='soc_safety_margin_shortfall')
            log=load(W/'portable_case'/r['replay_file'])
            hard=log['hard_constraint_events'];reasons.update(e['reason'] for e in hard)
            times += [e['time'] for e in hard];socs += [e['soc_pct'] for e in hard]
            notreturned.append(sum(v['kind']=='not_returned' for v in r['audit']['violations']))
            events.append(len(hard))
            bytruck=defaultdict(list)
            for tr in log['trace_segments']:bytruck[tr['truck_id']].append(tr)
            for tid,trs in bytruck.items():
                soc=log['initial_trucks'][tid]['soc_pct']
                for tr in sorted(trs,key=lambda t:(t['start'],t['end'],t['state'])):
                    state=tr['state']
                    if state in ['to_loader','loaded_haul','to_swap','returning']:
                        realized=tr['realized_soc_delta_pct'];planned=tr.get('planned_soc_delta_pct')
                        if planned is not None and abs(planned)>1e-9:ratio_errors.append(abs(realized/planned-1/.9))
                        soc-=realized
                        threshold=21.5808 if state=='loaded_haul' else 19 if state in ['to_swap','returning'] else 0
                        margin=soc-threshold
                        if margin < -.01:
                            negative_segments[state]+=1;shortfall_magnitudes[state].append(margin)
                    if state=='swapping':soc=100
            if sample is None and hard:
                event=hard[0];tid=event['truck_id'];trs=sorted(bytruck[tid],key=lambda t:(t['start'],t['end'],t['state']))
                sample={'scenario_id':r['scenario_id'],'policy':policy,'seed':r['parameters']['seed'],'event':event,'initial':log['initial_trucks'][tid],'final':log['final_trucks'][tid],'tail_segments':[{k:t.get(k) for k in ['start','end','state','from','to','planned_soc_delta_pct','realized_soc_delta_pct','target_id']} for t in trs[-8:]],'trace_keys':list(trs[-1]),'margins':r['audit']['margins']}
            fail_summaries.append({'seed':r['parameters']['seed'],'unreturned':notreturned[-1],'hard_events':len(hard),'margins':r['audit']['margins'],'min_kpi':r['kpi'].get('minimum_soc_pct'),'low_soc_events':r['kpi'].get('low_soc_events')})
        dd={'runs':len(pp),'audit_kinds':dict(kinds),'shortfall_run_counts':dict(shortfalls),'hard_event_reasons':dict(reasons),'hard_event_time_min':dist(times),'hard_event_soc_pct':dist(socs),'hard_events_per_run':dist(events),'unreturned_per_run':dist(notreturned),'segment_shortfalls':dict(negative_segments),'segment_shortfall_margins':{k:dist(v) for k,v in shortfall_magnitudes.items()},'realized_planned_ratio_max_error':max(ratio_errors) if ratio_errors else None,'sample':sample,'runs_detail':fail_summaries}
        report['failure_diagnosis'][policy]=dd
        print('FAILURE',policy,json.dumps(dd,ensure_ascii=False))
    (W/'results/new_old_diagnostic_analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
