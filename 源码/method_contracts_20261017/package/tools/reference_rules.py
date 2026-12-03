"""Small executable contract examples, NOT a mine simulation or scientific fit."""
import random,math,statistics

def condition_segment(model,vehicle_type,payload,grade,direction,distance_km,energy_mode,capacity_kwh=None):
    if not math.isfinite(distance_km) or distance_km<0:raise ValueError('INVALID_DISTANCE')
    if grade is not None and (not math.isfinite(grade) or not -20<=grade<=20):raise ValueError('INVALID_GRADE')
    grade_class='unknown' if grade is None else 'down' if grade< -2 else 'up' if grade>2 else 'flat'
    d=direction if model['direction_basis']=='mine_ab_ba' else None
    selected=[c for c in model['coefficients'] if (c['vehicle_type_id'],c['payload_state'],c['grade_class'],c['direction'])==(vehicle_type,payload,grade_class,d)]
    if len(selected)!=1:raise ValueError('MODEL_CONDITION_MISSING')
    rate=selected[0]['net_soc_pct_per_km']
    if energy_mode=='conservative_dispatch':rate=max(0,rate)
    elif energy_mode!='net_analysis':raise ValueError('INVALID_ENERGY_MODE')
    soc=distance_km*rate
    return {'distance_km':distance_km,'moving_time_min':distance_km*selected[0]['moving_time_min_per_km'],
            'soc_delta_pct':soc,'equivalent_energy_kwh_assumed':soc*capacity_kwh/100 if capacity_kwh is not None else None}

def evaluate_cost(run,scene,facilities,params):
    k=run['kpi'];hours=scene['shift_min']/60
    roles={f['properties']['facility_id']:f['properties']['facility_type'] for f in facilities['features']}
    if params['swap_fee_includes_energy'] and params['swap_service_fee_per_event'] is None:
        raise ValueError('SERVICE_PRICE_MISSING: bundled service requires an explicit service price')
    quantities={'energy_price_per_kwh':k['equivalent_energy_kwh_assumed'],
                'vehicle_fee_per_hour':len(scene['fleet'])*hours,'swap_service_fee_per_event':k['swap_count'],
                'maintenance_fee_per_km':k['empty_distance_km']+k['loaded_distance_km'],
                'shovel_fee_per_hour':sum(s['parallel_servers'] for s in scene['services'] if roles[s['facility_id']]=='loader')*hours,
                'station_fee_per_hour':sum(roles[s['facility_id']]=='swap' for s in scene['services'])*hours}
    items=[];omitted=[]
    for key,quantity in quantities.items():
        price=params[key]
        if key=='energy_price_per_kwh' and params['swap_fee_includes_energy']:
            omitted.append('energy_price_per_kwh:included_in_swap_service');continue
        if price is None:omitted.append(key);continue
        if not math.isfinite(price) or price<0:raise ValueError('INVALID_PRICE')
        items.append({'parameter':key,'quantity':quantity,'unit_price':price,'amount':price*quantity})
    revenue=params['revenue_per_t']
    if revenue is None:omitted.append('revenue_per_t')
    elif not math.isfinite(revenue) or revenue<0:raise ValueError('INVALID_REVENUE')
    total=sum(x['amount'] for x in items) if items else None;tons=k['total_tons']
    return {'run_ref':run['object_ref'],'currency_or_unit':params['currency_or_unit'],'components':items,'omitted_parameters':omitted,
            'total_accounted_cost':total,'accounted_cost_per_t':total/tons if total is not None and tons>0 else None,
            'conditional_net_revenue':revenue*tons-total if revenue is not None and total is not None else None,
            'energy_basis':'nominal_capacity_conversion_not_metering','empirical_enterprise_cost':False}

def eligible(runs,target):
    if not runs:return False
    return all(r['state']=='complete' and r['audit']['passed'] and (target is None or r['kpi']['total_tons']>=target) for r in runs)

def paired_difference(a,b,repetitions=10000,seed=20261017):
    aa={r['seed']:r['kpi']['total_tons'] for r in a};bb={r['seed']:r['kpi']['total_tons'] for r in b}
    if len(aa)!=len(a) or len(bb)!=len(b):raise ValueError('DUPLICATE_SEED')
    if not aa or set(aa)!=set(bb):raise ValueError('UNPAIRED_SEEDS')
    delta=[aa[s]-bb[s] for s in sorted(aa)];mean=statistics.mean(delta)
    if len(delta)<2:return mean,None
    rng=random.Random(seed);means=sorted(statistics.mean(rng.choices(delta,k=len(delta))) for _ in range(repetitions))
    def quantile(p):
        pos=(len(means)-1)*p;lo=int(pos);hi=min(lo+1,len(means)-1);return means[lo]+(means[hi]-means[lo])*(pos-lo)
    return mean,[quantile(.025),quantile(.975)]

def cache_dependencies(change):
    return {'topology':{'slices','facility_binding','reachability','route_cache','query_table','runs'},
            'facility_position':{'facility_binding','reachability','route_cache','runs'},
            'demand_coefficients':{'query_table','route_cache','runs'},
            'fleet_or_services':{'scenario_validation','runs'},
            'cost_only':{'cost_evaluation','comparison','exports'}}[change]

def verify_teaching_trace(run,scene,trace,reservations,packs):
    """Limited consistency checks on explicit fixtures, not a production auditor."""
    services={x['facility_id']:x for x in scene['services']};ready={}
    for facility,service in services.items():
        for j,t in enumerate(service['initial_pack_ready_min']):ready[(facility,f'pack{j}')]=t
    byvehicle={}
    for e in trace:
        if e['end_min']<e['start_min'] or e['end_min']>scene['shift_min']+1e-7:raise ValueError('TIMELINE_BOUNDARY')
        if e['vehicle_id'] is not None:byvehicle.setdefault(e['vehicle_id'],[]).append(e)
        for k in ['soc_before_pct','soc_after_pct']:
            if e[k] is not None and not 0<=e[k]<=100:raise ValueError('SOC_RANGE')
        if e['event_type']=='swap' and e['soc_before_pct']<scene['safety']['swap_arrival_min_soc_pct']:raise ValueError('SWAP_SOC')
        if e['event_type']=='return' and e['soc_after_pct']<scene['safety']['return_min_soc_pct']:raise ValueError('RETURN_SOC')
    for vehicle,events in byvehicle.items():
        events=sorted(events,key=lambda e:(e['start_min'],e['event_id']))
        for a,z in zip(events,events[1:]):
            if a['end_min']>z['start_min']+1e-7:raise ValueError('VEHICLE_OVERLAP')
            if abs(a['soc_after_pct']-z['soc_before_pct'])>1e-6:raise ValueError('SOC_DISCONTINUITY')
        if scene['safety']['require_shift_end_return'] and events[-1]['to_facility_id']!='PARK':raise ValueError('RETURN_MISSING')
    busy={}
    for r in sorted(reservations,key=lambda x:(x['start_min'],x['reservation_id'])):
        key=(r['facility_id'],r['server_id'])
        if busy.get(key,0)>r['start_min']+1e-7:raise ValueError('RESOURCE_OVERLAP')
        busy[key]=r['end_min']
    for p in sorted(packs,key=lambda x:(x['used_at_min'],x['event_id'])):
        key=(p['facility_id'],p['pack_slot_id'])
        if key not in ready or ready[key]>p['used_at_min']+1e-7:raise ValueError('PACK_NOT_READY')
        expected=p['used_at_min']+services[p['facility_id']]['pack_turnaround_from_service_start_min']
        if abs(expected-p['ready_again_at_min'])>1e-6:raise ValueError('PACK_CLOCK_MISMATCH')
        ready[key]=p['ready_again_at_min']
    return True
