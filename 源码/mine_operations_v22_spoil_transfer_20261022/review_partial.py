"""Diagnostic snapshot only; never selects or changes the frozen method."""
import statistics as st
import study as s
import importlib.util
spec=importlib.util.spec_from_file_location('spoil_transfer_analysis',s.W/'analyze.py')
analysis=importlib.util.module_from_spec(spec);spec.loader.exec_module(analysis)
enrich=analysis.enrich

def main():
    s.init();s.freeze()
    paths=sorted((s.R/'formal').glob('*.json'));new=[]
    for p in paths:
        r=s.read(p);new.append(enrich(r,s.R/r['replay_file'],'r14'))
    seeds={r['seed'] for r in new};groups={'r14':new}
    for r in s.read(s.HIST/'formal/spoil.json')['runs']:
        if r['parameters']['seed'] in seeds and r['label'] in ['alns','ss_ambc_b','fixed_1min','basic']:
            groups.setdefault(r['label'],[]).append(enrich(r,s.HIST/r['replay_file'],r['label']))
    keys=['total_tons','avg_shovel_utilization_pct','swap_count','load_queue_min','dump_queue_min','swap_queue_min',
      'dispatch_hold_min','empty_distance_km','unit_example_cost','mean_batch_size','mean_batch_window_min',
      'mean_return_clock_min','last_production_clock','returns_before1200','late_zero_job_swaps']
    result={p:dict(n=len(rows),means={k:st.mean(r['kpi'][k] for r in rows if r['kpi'][k] is not None)
      if any(r['kpi'][k] is not None for r in rows) else None for k in keys},
      cumulative={t:st.mean(r['cumulative_tons'][t] for r in rows) for t in rows[0]['cumulative_tons']},
      shovel_jobs={sid:st.mean(r['shovel_jobs'][sid] for r in rows) for sid in rows[0]['shovel_jobs']}) for p,rows in groups.items()}
    s.write(s.R/f'diagnostic_snapshot_{len(new)}.json',dict(partial=len(new)<20,seed_count=len(new),summary=result))
    print(s.json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
