"""Training-only multiscale pooled SOC-intensity calibration and held-out tests."""
from pathlib import Path
import json,gzip,hashlib,math
from collections import defaultdict,Counter
import numpy as np

W=Path(__file__).resolve().parent;DATA=W/'data';OUT=W/'results'
PAYLOADS=['empty','loaded'];GRADES=['down','flat','up','unknown'];DIRECTIONS=['ab','ba']
CELLS=[(p,g,d) for p in PAYLOADS for g in GRADES for d in DIRECTIONS]

def read_tasks():
    with gzip.open(DATA/'task_records.jsonl.gz','rt',encoding='utf8') as f:return [json.loads(s) for s in f]

def grades_from_training(scale,train_dates):
    rows=json.loads((DATA/f'slices_{scale}.json').read_text(encoding='utf8'))['segments']
    profiles=json.loads((DATA/'altitude_profiles_by_date.json').read_text(encoding='utf8'))
    vals=defaultdict(list)
    for p in profiles:
        if p['scale']==scale and p['date'] in train_dates:vals[p['segment_id']].append(p['altitude_median'])
    lanes=defaultdict(list)
    for row in rows:lanes[str(row['lane_uid'])].append(row)
    result={}
    for lane,segments in lanes.items():
        x=[];z=[];cursor=0.;sources=[]
        for s in segments:
            x.append(cursor+float(s['distance_m'])/2);cursor+=float(s['distance_m'])
            if vals[s['segment_id']]:z.append(float(np.median(vals[s['segment_id']])));sources.append('training_gps_altitude')
            elif s.get('z1') is not None and s.get('z2') is not None and min(float(s['z1']),float(s['z2']))>100 and abs(float(s['z2'])-float(s['z1']))/max(float(s['distance_m']),1)<.2:
                z.append((float(s['z1'])+float(s['z2']))/2);sources.append('map_elevation_checked')
            else:z.append(float('nan'));sources.append('unavailable')
        x=np.array(x);z=np.array(z)
        for i,s in enumerate(segments):
            keep=(abs(x-x[i])<=75)&np.isfinite(z);g=None;source='unavailable'
            if np.sum(keep)>=3 and np.ptp(x[keep])>=50:
                xx=x[keep]-np.mean(x[keep]);zz=z[keep]-np.median(z[keep]);slope=float(xx@zz/(xx@xx))
                resid=zz-slope*xx
                if abs(slope)<=.2 and np.median(abs(resid))<=5:
                    g=slope*100;source='training_profile_or_checked_map_150m'
            result[s['segment_id']]={'grade_ab_pct':g,'grade_source':source}
    return rows,result

def grade_class(g):return 'unknown' if g is None else 'down' if g< -2 else 'up' if g>2 else 'flat'

def feature(record,scale,grades,window=None):
    h=(window or record)['hist'][scale];x=np.zeros(len(CELLS));payload=record['payload_state']
    for key,km in h.items():
        sid,direction=key.rsplit('|',1);g=grades[sid]['grade_ab_pct']
        if g is not None and direction=='ba':g=-g
        x[CELLS.index((payload,grade_class(g),direction))]+=km
    # Missing map distance is allocated only to the unknown-grade class, not to flat road.
    missing=max(0,float((window or record)['distance_km'])-np.sum(x))
    x[CELLS.index((payload,'unknown','ab'))]+=missing
    return x

def macro_metrics(y,pred,groups):
    errors=np.asarray(pred)-np.asarray(y);by=defaultdict(list)
    for e,v in zip(errors,groups):by[v].append(float(e))
    details={v:{'mae':float(np.mean(abs(np.array(e)))),'rmse':float(np.sqrt(np.mean(np.array(e)**2))),'n':len(e)} for v,e in by.items()}
    return {'macro_mae':float(np.mean([s['mae'] for s in details.values()])),
            'macro_rmse':float(np.mean([s['rmse'] for s in details.values()])),
            'pooled_mae':float(np.mean(abs(errors))),'bias':float(np.mean(errors)),
            'n':len(y),'vehicles':len(by),'per_vehicle':details}

def fit_models(records,scale,grades,alpha_grid=(.1,1.,10.,100.)):
    x=np.array([feature(r,scale,grades) for r in records]);y=np.array([r['soc_delta_pct'] for r in records])
    priors={}
    for p in PAYLOADS:
        rates=[r['soc_delta_pct']/r['distance_km'] for r in records if r['payload_state']==p and r['soc_delta_pct']>0]
        priors[p]=float(np.mean(rates)) if rates else 0.
    m0=np.array([priors[p] for p,g,d in CELLS]);m1=m0.copy()
    for k,(p,g,d) in enumerate(CELLS):
        rates=[r['soc_delta_pct']/r['distance_km'] for i,r in enumerate(records) if r['payload_state']==p and int(np.argmax(x[i]))==k]
        if rates:
            weight=len(rates)/(len(rates)+20)
            m1[k]=weight*float(np.median(rates))+(1-weight)*m0[k]
    models={'legacy_type_mean':m0,'condition_pooled':m1}
    # Non-overlapping >=500m observations supply the aggregate design matrix.
    wx=[];wy=[]
    for r in records:
        for window in r['windows']:
            xx=feature(r,scale,grades,window)
            if np.sum(xx)>=.5:wx.append(xx);wy.append(window['soc_delta_pct'])
    a=np.asarray(wx);b=np.asarray(wy)
    if len(a)>=len(CELLS):
        for alpha in alpha_grid:
            coeff=np.linalg.solve(a.T@a+alpha*np.eye(len(CELLS)),a.T@b+alpha*m1)
            # Net downhill changes may be negative. Other cells use a nonnegative planning intensity.
            coeff=np.array([np.clip(c,-5 if g=='down' else 0,30) for c,(p,g,d) in zip(coeff,CELLS)])
            models[f'joint_shrinkage_{alpha:g}']=coeff
    return models

def choose(train,val,scale,grades):
    models=fit_models(train,scale,grades);x=np.array([feature(r,scale,grades) for r in val]);y=[r['soc_delta_pct'] for r in val];groups=[r['vehicle'] for r in val]
    scores={name:macro_metrics(y,x@coeff,groups) for name,coeff in models.items()}
    best=min(v['macro_mae'] for v in scores.values())
    # Within one percent of the best, retain the least complex candidate.
    priority=lambda n:0 if n=='legacy_type_mean' else 1 if n=='condition_pooled' else 2
    selected=min((n for n in models if scores[n]['macro_mae']<=best*1.01+1e-12),key=lambda n:(priority(n),scores[n]['macro_mae']))
    return models,scores,selected

def evaluate(records,scale,grades,models):
    if not records:return {}
    x=np.array([feature(r,scale,grades) for r in records]);y=[r['soc_delta_pct'] for r in records];v=[r['vehicle'] for r in records]
    return {name:macro_metrics(y,x@c,v) for name,c in models.items()}

def main():
    OUT.mkdir(exist_ok=True);all_records=read_tasks();records=[r for r in all_records if r['valid_for_model']]
    dates=sorted(set(r['date'] for r in all_records));n=len(dates);train_dates=dates[:int(n*.6)];val_dates=dates[int(n*.6):int(n*.8)];test_dates=dates[int(n*.8):]
    train=[r for r in records if r['date'] in train_dates];val=[r for r in records if r['date'] in val_dates];test=[r for r in records if r['date'] in test_dates]
    if min(len(train),len(val),len(test))<20:raise ValueError('Too few independent tasks for the declared protocol')
    report={'schema':'energy-validation.v1','split':{'train_dates':train_dates,'validation_dates':val_dates,'test_dates':test_dates,
              'train_tasks':len(train),'validation_tasks':len(val),'test_tasks':len(test)},'scales':{},'novel_experiments':True,
              'heldout_slice_truth_available':False,'vehicle_type_evidence':'observed serial family R145; dn105 simulations are configured scenarios'}
    for scale in ('30','50'):
        rows,grades=grades_from_training(scale,set(train_dates));models,scores,selected=choose(train,val,scale,grades)
        # Preserve three conceptual methods, with the joint regularization chosen on validation only.
        joints=[name for name in models if name.startswith('joint_')]
        joint=min(joints,key=lambda name:scores[name]['macro_mae']) if joints else None
        primary={name:models[name] for name in ['legacy_type_mean','condition_pooled',joint] if name}
        results=evaluate(test,scale,grades,primary)
        coeff=models[selected];xtrain=np.array([feature(r,scale,grades) for r in train])
        # Transport time target excludes observed low-speed dwell; no held-out speed is an input.
        t=np.array([max(0,r['observed_duration_min']-r['stop_min']) for r in train])
        tc=np.linalg.solve(xtrain.T@xtrain+10*np.eye(len(CELLS)),xtrain.T@t+10*np.full(len(CELLS),3.))
        tc=np.clip(tc,60/45,60/3)
        xt=np.array([feature(r,scale,grades) for r in test]);actual_time=[max(0,r['observed_duration_min']-r['stop_min']) for r in test]
        time_metrics=macro_metrics(actual_time,xt@tc,[r['vehicle'] for r in test])
        xv=np.array([feature(r,scale,grades) for r in val]);residual=np.array([r['soc_delta_pct'] for r in val])-xv@coeff
        model={'schema':'slice-energy-model.v1','scale_m':int(scale),'cells':CELLS,'selected':selected,
               'coefficients':coeff.tolist(),'time_coefficients_min_per_km':tc.tolist(),'all_model_coefficients':{k:v.tolist() for k,v in primary.items()},
               'validation_residual_q05_q95':np.quantile(residual,[.05,.95]).tolist(),'training_dates':train_dates,
               'selection_dates':val_dates,'grade_profiles':grades,'calibration_support_tasks':len(train)}
        (OUT/f'model_{scale}.json').write_text(json.dumps(model,ensure_ascii=False,indent=2),encoding='utf8')
        predictions=[]
        for i,r in enumerate(test):
            predictions.append({'task_id':r['task_id'],'vehicle':r['vehicle'],'date':r['date'],'payload':r['payload_state'],
                                'observed_soc_delta_pct':r['soc_delta_pct'],'predicted_soc_delta_pct':float(xt[i]@coeff),
                                'observed_moving_time_min':actual_time[i],'predicted_moving_time_min':float(xt[i]@tc)})
        (OUT/f'predictions_{scale}.json').write_text(json.dumps(predictions,ensure_ascii=False),encoding='utf8')
        # Independent vehicle leave-out: rebuild grade profiles without that vehicle's GPS is not claimed here.
        # Use map-only grade profiles to ensure no held-out vehicle observations enter profile fitting.
        _,map_grades=grades_from_training(scale,set())
        loco=[]
        for vehicle in sorted(set(r['vehicle'] for r in records)):
            tr=[r for r in train if r['vehicle']!=vehicle];vv=[r for r in val if r['vehicle']!=vehicle];tt=[r for r in test if r['vehicle']==vehicle]
            if min(len(tr),len(vv),len(tt))<10:continue
            mm,ss,sel=choose(tr,vv,scale,map_grades)
            metrics=evaluate(tt,scale,map_grades,{sel:mm[sel]})[sel]
            loco.append({'heldout_vehicle':vehicle,'selected':sel,**metrics})
        # Route families are defined from observed lane identity, never from the energy label.
        def family(r):
            lanes=defaultdict(float)
            for key,km in r['hist'][scale].items():lanes[key.split('|')[0].split('_')[0]]+=km
            return '|'.join(sorted(sorted(lanes,key=lanes.get,reverse=True)[:3]))
        families=Counter(family(r) for r in train)
        route_tests=[]
        for fam,count in families.most_common():
            if len(route_tests)>=3:break
            tr=[r for r in train if family(r)!=fam];vv=[r for r in val if family(r)!=fam];tt=[r for r in test if family(r)==fam]
            if count<30 or min(len(tr),len(vv),len(tt))<10:continue
            mm,ss,sel=choose(tr,vv,scale,map_grades)
            route_tests.append({'heldout_lane_family':fam,'selected':sel,**evaluate(tt,scale,map_grades,{sel:mm[sel]})[sel]})
        report['scales'][scale]={'selected_model':selected,'joint_model_selected_alpha':joint,'validation':scores,'test':results,
                  'time_test':time_metrics,'leave_vehicle_out':loco,'leave_route_out':route_tests,
                  'grade_source_counts':dict(Counter(g['grade_source'] for g in grades.values())),
                  'grade_cell_support_km':{str(CELLS[i]):float(xtrain[:,i].sum()) for i in range(len(CELLS))}}
        # Complete query table: SOC remains percentage; configured capacities are explicit assumptions.
        query=[];base=json.loads((W.parent/'real_mine_reconstruction/outputs/complete_energy_model_table.json').read_text(encoding='utf8'))
        old_lookup={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in base['rows']} if scale=='30' else {}
        for row in rows:
            for direction in DIRECTIONS:
                g=grades[row['segment_id']]['grade_ab_pct'];g= -g if g is not None and direction=='ba' else g
                for truck,capacity in [('dn145',850.),('dn105',620.)]:
                    for payload in PAYLOADS:
                        k=CELLS.index((payload,grade_class(g),direction));rate=max(0,float(coeff[k]))
                        if truck=='dn105':rate*=.92
                        speed=60/float(tc[k]);length=float(row['distance_m'])
                        query.append({'segment_id':row['segment_id'],'lane_uid':row['lane_uid'],'direction':direction,'truck_type':truck,
                                      'payload_state':payload,'distance_m':length,'grade_pct':g,'grade_source':grades[row['segment_id']]['grade_source'],
                                      'speed_kmh':speed,'travel_time_min':length/1000*tc[k], 'soc_drop_pct_per_km':rate,
                                      'soc_delta_pct':length/1000*rate,'energy_kwh_per_km':rate*capacity/100,
                                      'source':'training_condition_calibration' if truck=='dn145' else 'configured_truck_scaling',
                                      'confidence':'task_validated_not_slice_measured' if truck=='dn145' else 'scenario_assumption',
                                      'sample_count':len(train),'capacity_kwh_assumed':capacity,'assumption_note':'slice estimate from aggregate observations; net negative intensities truncated only for conservative dispatch query'})
        table={'metadata':{'version':'operations-energy-v1','scale_m':int(scale),'selected':selected,'training_dates':train_dates,
                           'rows':len(query),'capacity_source':'configured_nominal_not_independent_metering','negative_intensity_dispatch_rule':'clip at zero; analysis retains signed net intensity'},'rows':query}
        (OUT/f'query_table_{scale}.json').write_text(json.dumps(table,ensure_ascii=False),encoding='utf8')
        print(json.dumps({'scale':scale,'selected':selected,'test':results,'time':time_metrics},ensure_ascii=False),flush=True)
    (OUT/'validation_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':main()
