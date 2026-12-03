"""Facility-level diagnostics from archived traces only."""
from collections import Counter,defaultdict
from pathlib import Path
import experiment as e

def main():
    e.init();e.freeze()
    from replay_io import load
    a=e.read(e.R/'analysis.json');out={}
    for policy in ['ss_ambc_b_consistent','ss_ambc_b_fair','alns']:
        waits=Counter();loads=Counter();jobs=Counter();loaded=defaultdict(lambda:[0.,0.])
        for row in a['rows']:
            if row['policy']!=policy:continue
            assert e.sha(Path(row['source_replay']))==row['replay_sha256']
            log=load(Path(row['source_replay']))
            for x in log['trace_segments']:
                if x['state']=='queue_dump':waits[x['to']]+=x['end']-x['start']
                if x['state']=='queue_load':loads[x['to']]+=x['end']-x['start']
                if x['state']=='loaded_haul':
                    z=loaded[x['from']];z[0]+=1;z[1]+=x.get('realized_soc_delta_pct',0)
            for x in log['production_events']:jobs[x['dump_id']]+=1
        out[policy]=dict(dump_waits={k:v/20 for k,v in waits.items()},
          dump_jobs={k:v/20 for k,v in jobs.items()},load_waits={k:v/20 for k,v in loads.items()},
          loaded_soc_per_trip={k:v[1]/v[0] for k,v in loaded.items()})
    e.write(e.R/'resource_review.json',out);print('60 archived replays reviewed without new simulations')

if __name__=='__main__':main()


