"""Paired material/continuation review from existing new runs and old archives."""
from pathlib import Path
from collections import defaultdict,Counter
import sys,json,statistics as st,math,hashlib,argparse
sys.path.insert(0,'D:/boonray_migration_20261021')
import resume_v20
import experiment as parent

DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合生产优先与任务延续改进_20261022')

def enrich(row,replay):
    from replay_io import load
    z=load(replay);k=dict(row['kpi'])
    assert parent.sha(replay)==row['replay_sha256']
    assert row['parent_model_sha256']==parent.ENGINE.table_hash
    assert k['shift_minutes']==1260 and z['scenario']['nominal_battery_capacity_kwh']==800
    from joint_fields import SPEC
    assert all(z['scenario'][key]==value for key,value in SPEC.items())
    assert [row['parameters'][key] for key in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
    k.update(parent.extra_metrics(z))
    from src.independent_audit import audit_serialized_log
    audit=audit_serialized_log(z,parent.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/k['total_tons']
    k['after_return_parked_min']=sum(max(0,1260-x['time']) for x in z['return_events'])
    k['empty_minutes_per_trip']=sum(x['end']-x['start'] for x in z['trace_segments'] if x['state']=='to_loader')/k['completed_trips']
    k['returns_before1200']=sum(x['time']<1200 for x in z['return_events'])
    states=Counter()
    for x in z['trace_segments']:states[x['state']]+=max(0,min(1260,x['end'])-x['start'])
    k['approach_driving_min']=states['to_loader']
    k['loaded_driving_min']=states['loaded_haul']
    prod=defaultdict(list);tr=defaultdict(list)
    for x in z['production_events']:prod[x['truck_id']].append(x)
    for x in z['trace_segments']:tr[x['truck_id']].append(x)
    ss=[]
    for tid,vs in tr.items():
        swaps=sorted([v for v in vs if v['state']=='swapping'],key=lambda v:v['end'])
        for i,v in enumerate(swaps):
            end=swaps[i+1]['start'] if i+1<len(swaps) else 1260.001
            jobs=[x for x in prod[tid] if v['end']-.002<x['time']<end]
            ss.append(dict(at=v['end'],jobs=len(jobs),coal=sum(x['material']=='coal' for x in jobs)))
    for lo,hi in [(0,1050),(1050,1170),(1170,1260)]:
        values=[v for v in ss if lo<=v['at']<hi]
        k[f'swaps_{lo}_{hi}']=len(values);k[f'zero_productive_swaps_{lo}_{hi}']=sum(v['jobs']==0 for v in values)
        k[f'post_swap_jobs_{lo}_{hi}']=sum(v['jobs'] for v in values)
    k['last_production_clock']=st.mean(max((x['time'] for x in prod[t['truck_id']]),default=0) for t in z['return_events'])
    material_travel={}
    for material in ['coal','spoil']:
        trips=[x for x in z['trace_segments'] if x['state'] in ['to_loader','loaded_haul'] and x.get('material')==material]
        tons=k[material+'_tons']
        material_travel[material]=dict(
          approach_and_loaded_kwh_per_t=sum(x.get('realized_soc_delta_pct',0)*8 for x in trips)/tons,
          approach_and_loaded_km_per_t=sum(x.get('distance_m',0)/1000 for x in trips)/tons)
    bytime={str(at):{m:sum(x['payload_t'] for x in z['production_events'] if x['time']<=at and x['material']==m) for m in ['coal','spoil']} for at in [0,210,420,630,840,1050,1110,1170,1200,1230,1260]}
    scalar_kpi={key:value for key,value in k.items() if isinstance(value,(int,float,bool)) or value is None}
    return dict(seed=row['parameters']['seed'],kpi=scalar_kpi,audit_passed=audit['passed'],cumulative=bytime,
                chain_diagnostics=k.get('chain_diagnostics',{}),shovel_jobs=k.get('shovel_jobs',{}),
                material_travel=material_travel,
                source_replay=str(replay),replay_sha256=row['replay_sha256'],elapsed_seconds=row['elapsed_seconds'])

def mean(rows,key):return st.mean(r['kpi'][key] for r in rows)
def paired(new,old,key):
    from scipy.stats import t
    b={r['seed']:r for r in old};values=[r['kpi'][key]-b[r['seed']]['kpi'][key] for r in new]
    mu=st.mean(values);half=float(t.ppf(.975,len(values)-1))*st.stdev(values)/math.sqrt(len(values)) if len(values)>1 else None
    return dict(mean_difference=mu,ci95=[mu-half,mu+half] if half is not None else None,
      positive=sum(v>0 for v in values),zero=sum(v==0 for v in values),negative=sum(v<0 for v in values))

def main():
    p=argparse.ArgumentParser();p.add_argument('revision');args=p.parse_args();parent.init();parent.freeze()
    root=DEST/'实验归档'/args.revision;paths=sorted((root/'formal').glob('*.json'))
    new=[]
    for path in paths:
        row=parent.read(path);assert row['design_sha256']==parent.sha(root/'design.json')
        new.append(enrich(row,root/row['replay_file']))
    assert new,'No results'
    archived=parent.read(parent.R/'analysis.json')['rows'];old={}
    alns_sources={x['parameters']['seed']:x for x in parent.read(parent.HIST/'formal/mixed.json')['runs'] if x['label']=='alns'}
    # Recalculate the same continuation metrics for all compared sources.
    for policy in ['ss_ambc_b_consistent','alns']:
        old[policy]=[]
        for row in archived:
            if row['policy']!=policy or row['seed'] not in {r['seed'] for r in new}:continue
            # The full source run carries exact energy and service diagnostics.
            if policy=='ss_ambc_b_consistent':source=parent.read(parent.R/'formal'/f"{row['seed']}.json")
            else:
                source=alns_sources[row['seed']]
            old[policy].append(enrich(source,Path(row['source_replay'])))
    keys=['coal_tons','spoil_tons','total_tons','swap_count','preventive_swap_count','forced_swap_count',
      'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','load_queue_min','dump_queue_min','swap_queue_min',
      'mean_return_clock_min','after_return_parked_min','returns_before1200','last_production_clock',
      'dispatch_hold_min','empty_minutes_per_trip','empty_distance_km','unit_example_cost','equivalent_kwh_per_t',
      'mean_batch_size','mean_batch_window_min','post_assignment_repairs','return_deadline_forced_clears','avg_shovel_utilization_pct',
      'decision_time_total_ms','decision_time_mean_ms','decision_time_p95_ms','batch_count',
      'approach_driving_min','loaded_driving_min','returned_trucks','unreturned_trucks','low_soc_events','hard_constraint_violations',
      'swaps_1050_1170','zero_productive_swaps_1050_1170','post_swap_jobs_1050_1170',
      'swaps_1170_1260','zero_productive_swaps_1170_1260','post_swap_jobs_1170_1260']
    groups={'new':new,**old};summary={}
    for name,rows in groups.items():
        summary[name]=dict(n=len(rows),audit_passed=sum(r['audit_passed'] for r in rows),
          means={key:mean(rows,key) for key in keys},elapsed_seconds=st.mean(r['elapsed_seconds'] for r in rows),
          worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows),
          cumulative={at:{m:st.mean(r['cumulative'][at][m] for r in rows) for m in ['coal','spoil']} for at in rows[0]['cumulative']})
        for field in ['shovel_jobs','chain_diagnostics']:
            all_keys=set().union(*(r[field] for r in rows))
            summary[name][field]={key:st.mean(r[field].get(key,0) for r in rows) for key in sorted(all_keys)}
        summary[name]['material_travel']={m:{k:st.mean(r['material_travel'][m][k] for r in rows)
          for k in rows[0]['material_travel'][m]} for m in ['coal','spoil']}
    comparison={name:{key:paired(new,rows,key) for key in keys} for name,rows in old.items()}
    point_gate={key:summary['new']['means'][key]>=summary['alns']['means'][key] for key in ['coal_tons','spoil_tons','total_tons']}
    result=dict(revision=args.revision,complete_20=len(new)==20,summary=summary,paired=comparison,
      gate=dict(point_means=point_gate,all_audits=all(x['audit_passed'] for x in new),
        passed=len(new)==20 and all(point_gate.values()) and all(x['audit_passed'] for x in new)),
      exploratory_reused_seeds=True,baseline_new_runs=0,rows=groups)
    parent.write(root/'comparison.json',result)
    print(json.dumps({k:v for k,v in result.items() if k in ['revision','complete_20','summary','gate']},ensure_ascii=False))

if __name__=='__main__':main()
