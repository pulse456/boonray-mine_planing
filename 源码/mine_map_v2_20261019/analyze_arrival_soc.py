"""Describe the existing 40 low-demand-estimate runs; never change acceptance records."""
from pathlib import Path
from collections import defaultdict
import json,sys
import numpy as np
from scipy.stats import t
from replay_io import load
W=Path(__file__).resolve().parent

def stats(a):
    x=np.asarray(a,dtype=float);m=float(x.mean());half=float(t.ppf(.975,len(x)-1)*x.std(ddof=1)/np.sqrt(len(x))) if len(x)>1 else 0
    return {'mean':m,'ci95':[m-half,m+half],'min':float(x.min()),'max':float(x.max()),'n':len(x)}

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    source=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf-8'))
    grouped=defaultdict(list);arrival_events=defaultdict(list)
    for r in source['runs']:
        if r['scenario_id']!='planned_energy_factor_0.9':continue
        log=load(W/'portable_case'/r['replay_file']);bytruck=defaultdict(list);arrivals=[]
        for tr in log['trace_segments']:bytruck[tr['truck_id']].append(tr)
        for tid,trs in bytruck.items():
            soc=log['initial_trucks'][tid]['soc_pct']
            for tr in sorted(trs,key=lambda a:(a['start'],a['end'],a['state'])):
                if tr['state'] in ['to_loader','loaded_haul','to_swap','returning']:
                    soc-=tr['realized_soc_delta_pct']
                if tr['state']=='swapping':
                    # Queuing has no auxiliary-energy model. Pre-service SOC equals
                    # arrival SOC and includes zero-distance station transfers.
                    if tr['end']<=log['shift_min']+.01:arrivals.append(float(soc))
                    soc=100.
        assert arrivals and len(arrivals)==r['kpi']['swap_count']
        policy=r['parameters']['policy'];arrival_events[policy]+=arrivals
        grouped[policy].append({'seed':r['parameters']['seed'],'arrival_count':len(arrivals),'arrival_mean_soc_pct':float(np.mean(arrivals)),'arrival_min_soc_pct':min(arrivals),'arrival_p05_soc_pct':float(np.quantile(arrivals,.05)),'arrival_p01_soc_pct':float(np.quantile(arrivals,.01)),'arrival_below_19_count':sum(v<19 for v in arrivals),'arrival_below_19_fraction':sum(v<19 for v in arrivals)/len(arrivals),'arrival_below_18p99_count':sum(v<18.99 for v in arrivals),'arrival_at_or_below_0_count':sum(v<=0 for v in arrivals),'minimum_all_state_soc_pct':r['audit']['margins']['minimum_soc_pct'],'unreturned_trucks':r['kpi']['unreturned_trucks'],'safe_stop_count':r['kpi']['hard_constraint_violations'],'total_tons':r['kpi']['total_tons'],'coal_tons':r['kpi']['coal_tons'],'spoil_tons':r['kpi']['spoil_tons'],'swap_count':r['kpi']['swap_count'],'post_assignment_repairs':r['kpi']['post_assignment_repairs'],'audit_passed':r['audit']['passed']})
    result={'scope':'postprocessing of existing runs only; original audits unchanged','scenario':'energy planned=0.9 reference, executed=1 reference; NOT SOC measurement bias','summary':{},'paired_ss_minus_fixed':{},'run_details':dict(grouped)}
    metrics=[k for k in grouped['ss_ambc'][0] if k not in ['seed','audit_passed']]
    for policy,rows in grouped.items():
        ev=arrival_events[policy]
        result['summary'][policy]={'run_macro_statistics':{k:stats([r[k] for r in rows]) for k in metrics},'pooled_arrivals_descriptive_only':{'n':len(ev),'mean':float(np.mean(ev)),'p01':float(np.quantile(ev,.01)),'p05':float(np.quantile(ev,.05)),'median':float(np.median(ev)),'min':min(ev),'max':max(ev),'below19_count':sum(v<19 for v in ev),'below18p99_count':sum(v<18.99 for v in ev),'at_or_below0_count':sum(v<=0 for v in ev)},'runs_with_any_nonpositive_arrival':sum(r['arrival_at_or_below_0_count']>0 for r in rows),'runs_all_arrivals_positive':sum(r['arrival_at_or_below_0_count']==0 for r in rows),'complete_audit_passed':sum(r['audit_passed'] for r in rows)}
    a={r['seed']:r for r in grouped['ss_ambc']};b={r['seed']:r for r in grouped['fixed_0p050']}
    for k in metrics:result['paired_ss_minus_fixed'][k]=stats([a[s][k]-b[s][k] for s in sorted(a)])
    target=W/'results/arrival_soc_postprocessing_20261020.json';target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='run_details'},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
