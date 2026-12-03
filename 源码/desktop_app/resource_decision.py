"""Evaluate saved resource plans under a common tariff and per-shift targets."""
from statistics import mean

from core import evaluate
from operations import RESOURCE_KEYS,cost_coverage

GOALS = {'total_tons':('tonnes','总'), 'coal_tons':('coal','煤'), 'spoil_tons':('spoil','剥')}
FACILITY_TYPES = ('shovels','stations')


def actual_facilities(result, configuration):
    kpi=result['kpi']; scenario=kpi.get('scenario',{}); params=result['parameters']
    fields=(('published_active_shovel_ids','active_shovel_ids','shovel_jobs'),
            ('published_active_station_ids','active_station_ids','station_service_counts'))
    found={}
    for kind,(saved,configured,reported),expected in zip(FACILITY_TYPES,fields,configuration[1:3]):
        identities=scenario.get(saved) or params.get(configured) or kpi.get(reported) or ()
        if len(identities)==len(set(identities))==expected:
            found[kind]=sorted(identities)
    return found


def price_cell(cell,costs):
    """Reprice a V12 cell from its original quantities using the project tariff."""
    records=[]
    for entry in cell['entries']:
        if not entry.get('usage'):
            return {**cell,'cost_ready':False}
        result=dict(run_id=str(entry['seed']),result_identity=entry['digest'], kpi={
            **entry['usage'],'total_tons':entry['tonnes'],'coal_tons':entry['coal'],'spoil_tons':entry['spoil']},
            parameters=dict(zip(RESOURCE_KEYS,cell['configuration']),shift_min=1260),audit={'passed':entry['audit']})
        value=evaluate(result,costs)
        records.append({**entry,'cost':value['unit_cost'],'amount':value['total']})
    amounts=[r['amount'] for r in records]; tons=sum(e['tonnes'] for e in records)
    value=sum(amounts)/tons if tons and all(a is not None for a in amounts) else None
    return {**cell,'entries':records,'cost':value,'cost_ready':not cost_coverage(costs)}


def inspect_cell(cell, targets):
    records=cell['entries']; expected=cell['counts'][1]
    declared=all(key in targets for key in GOALS)
    seeds={entry['seed'] for entry in records}
    complete=len(seeds)==len(records)==expected and bool(expected) and all(e['tonnes'] is not None for e in records)
    passes=[]
    for entry in records:
        status={}
        for key,threshold in targets.items():
            value=entry.get(GOALS[key][0])
            status[key]=value>=threshold if value is not None else None
        passes.append({**entry,'checks':status,'meets':all(v is True for v in status.values()) if declared else None})
    totals={key:sum(row['checks'].get(key) is True for row in passes) for key in GOALS if key in targets}
    both=sum(row['meets'] is True and row['audit'] is True for row in passes)
    facilities={}
    for kind in FACILITY_TYPES:
        ids=[row.get('facilities',{}).get(kind) for row in records]
        if complete and ids and ids[0] and all(group==ids[0] for group in ids):facilities[kind]=ids[0]
    return {**cell,'entries':passes,'facilities':facilities,'goal_counts':totals,'joint_passes':both,
            'goals_pass':declared and complete and all(row['meets'] is True for row in passes),
            'audit_pass':complete and all(row['audit'] is True for row in passes),
            'eligible':declared and complete and both==expected and cell.get('cost_ready',False) and cell['cost'] is not None}


def capacity_gain(base,candidate):
    """Compare auditable, fully matched shifts for one strategy and a larger resource bundle."""
    if (not base['audit_pass'] or not candidate['audit_pass'] or base['method']!=candidate['method']
            or base.get('load_profile')!=candidate.get('load_profile')
            or any(a>b for a,b in zip(base['configuration'],candidate['configuration']))
            or base['configuration']==candidate['configuration']):
        return None
    original={r['seed']:r for r in base['entries']}
    updated={r['seed']:r for r in candidate['entries']}
    if original.keys()!=updated.keys():return None
    differences={key:mean(row[key]-original[seed][key] for seed,row in updated.items())
                 for key in ('tonnes','coal','spoil')
                 if all(row.get(key) is not None and original[seed].get(key) is not None for seed,row in updated.items())}
    baseline=mean(row['tonnes'] for row in original.values())
    return dict(**differences, count=len(updated), percent=100*differences['tonnes']/baseline if baseline else None)
