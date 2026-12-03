"""Read-only validation of all archived time fields, independent of dispatch."""
from pathlib import Path
import hashlib
import json
from travel_uncertainty import factor
from replay_io import load
from operations_engine import OperatingEngine
from study_arrival import read,write

W=Path(__file__).resolve().parent


def main():
    engine=OperatingEngine();rows=read(W/'results/completed.json')['runs']
    counts=0;forecasts=[];realized=[];errors=[]
    for r in rows:
        p=W/r['replay_file']
        assert hashlib.sha256(p.read_bytes()).hexdigest()==r['replay_sha256']
        assert r['model_sha256']==engine.table_hash
        log=load(p);s=log['scenario'];seed=r['parameters']['seed']
        assert s['travel_field_seed']==seed
        for tr in log['trace_segments']:
            if tr['state'] not in ['to_loader','loaded_haul','to_swap','returning']:
                continue
            payload='loaded' if tr['state']=='loaded_haul' else 'empty'
            route=engine.network.shortest_route(tr['from'],tr['to'],tr['truck_type'],payload)
            base=route.travel_time_min*s.get('travel_time_factor',1.)
            depart=tr['travel_departure_min']
            assert abs(depart-tr['start'])<=.002
            fp=factor(seed,tr['from'],tr['to'],tr['truck_type'],payload,depart,.05,5.,'forecast')
            ep=factor(seed,tr['from'],tr['to'],tr['truck_type'],payload,depart,.05,5.,'execution')
            assert abs(tr['forecast_travel_time_min']-base*fp)<.002
            assert abs((tr['end']-tr['start'])-base*ep)<.002
            assert abs(tr['realized_time_perturbation_min']-base*(ep-1))<.002
            if base>1e-8:
                forecasts.append(fp-1);realized.append(ep-1);errors.append(ep-fp)
            counts+=1
    write(W/'results/archive_time_verification.json',{
        'runs':len(rows),'travel_records_reconstructed':counts,'all_replay_hashes_matched':True,
        'all_forecasts_match_forecast_field':True,'all_actual_durations_match_execution_field':True,
        'forecast_error_fraction_range':[min(forecasts),max(forecasts)],
        'execution_variation_fraction_range':[min(realized),max(realized)],
        'departure_conditioned_relative_mae_pct':100*sum(abs(x) for x in errors)/len(errors),
        'departure_conditioned_relative_rmse_pct':100*(sum(x*x for x in errors)/len(errors))**.5,
        'not_dispatch_to_task_end_eta_accuracy':True})
    print(json.dumps({'verified_runs':len(rows),'travel_records':counts}),flush=True)


if __name__=='__main__':main()
