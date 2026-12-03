from pathlib import Path
import json,hashlib
from collections import defaultdict
import numpy as np
from calibrate import read_tasks,feature,grades_from_training,CELLS

W=Path(__file__).resolve().parent

def main():
    sources=json.loads((W/'sources.json').read_text(encoding='utf8'))
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==s['sha256'] for p,s in sources.items())
    tasks=read_tasks();assert len(tasks)==13998
    report=json.loads((W/'results/validation_report.json').read_text(encoding='utf8'));split=report['split']
    dates=[set(split[k]) for k in ['train_dates','validation_dates','test_dates']]
    assert not(dates[0]&dates[1] or dates[1]&dates[2] or dates[0]&dates[2])
    valid=[r for r in tasks if r['valid_for_model']];test=[r for r in valid if r['date'] in dates[2]]
    assert len(valid)==10368 and len(test)==1500
    extra={'sources_unchanged':True,'date_partition_disjoint':True,'task_count':len(tasks),'valid_count':len(valid),'scales':{}}
    for scale in ['30','50']:
        model=json.loads((W/f'results/model_{scale}.json').read_text(encoding='utf8'));coef=np.array(model['coefficients']);grades=model['grade_profiles']
        _,regrade=grades_from_training(scale,dates[0]);assert grades==regrade
        features=np.array([feature(r,scale,grades) for r in test]);assert np.allclose(features.sum(axis=1),[r['distance_km'] for r in test])
        y=np.array([r['soc_delta_pct'] for r in test]);pred=features@coef
        saved=json.loads((W/f'results/predictions_{scale}.json').read_text(encoding='utf8'))
        assert np.allclose(pred,[r['predicted_soc_delta_pct'] for r in saved])
        old=features@np.array(model['all_model_coefficients']['legacy_type_mean'])
        dispatch_pred=features@np.maximum(coef,0)
        by=defaultdict(list)
        for r,a,b,c in zip(test,y,pred,old):by[r['vehicle']].append(abs(b-a)-abs(c-a))
        delta=np.array([np.mean(v) for v in by.values()]);rng=np.random.default_rng(20261014)
        draws=np.mean(delta[rng.integers(0,len(delta),size=(10000,len(delta)))],axis=1)
        lo,hi=model['validation_residual_q05_q95'];coverage=float(np.mean((y>=pred+lo)&(y<=pred+hi)))
        window_y=[];window_pred=[]
        for r in test:
            for win in r['windows']:
                window_y.append(win['soc_delta_pct']);window_pred.append(float(feature(r,scale,grades,win)@coef))
        errors=np.array(window_pred)-np.array(window_y)
        extra['scales'][scale]={'paired_vehicle_mae_difference':float(delta.mean()),'bootstrap_ci95':np.quantile(draws,[.025,.975]).tolist(),
                               'empirical_interval_test_coverage':coverage,'interval_width_soc_pct':hi-lo,'heldout_window_count':len(errors),
                               'window_mae':float(np.mean(abs(errors))),'window_rmse':float(np.sqrt(np.mean(errors**2))),
                               'conservative_query_task_mae':float(np.mean([np.mean(abs(dispatch_pred[np.array([r['vehicle']==v for r in test])]-y[np.array([r['vehicle']==v for r in test])])) for v in by])),
                               'note':'interval empirical and not an operational safety guarantee; vehicle leaveout uses map-only grades'}
    (W/'results/calibration_checks.json').write_text(json.dumps(extra,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(extra,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
