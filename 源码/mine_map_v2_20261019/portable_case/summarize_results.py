from pathlib import Path
from collections import defaultdict,Counter
import json
from operations_engine import operating_cost
from run_experiments import ci
W=Path(__file__).resolve().parent
def main():
    d=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf-8'));assert d['run_count']==820
    resources=[r for r in d['runs'] if r['scenario_id'] in d['configuration_grid']];assert len(resources)==660
    groups=defaultdict(list)
    for r in resources:groups[(r['scenario_id'],r['parameters']['policy'])].append(r)
    params={'energy_price_per_kwh':1,'vehicle_fee_per_hour':10,'swap_service_fee_per_event':20,'currency_or_unit':'normalized accounting units'}
    summary=[]
    for (name,policy),rr in sorted(groups.items()):
        costs=[operating_cost(r,params) for r in rr]
        summary.append({'scenario_id':name,'policy':policy,'audit_passed':sum(r['audit']['passed'] for r in rr),'total_tons':ci([r['kpi']['total_tons'] for r in rr]),'coal_tons':ci([r['kpi']['coal_tons'] for r in rr]),'spoil_tons':ci([r['kpi']['spoil_tons'] for r in rr]),'accounted_cost':ci([c['total_accounted_cost'] for c in costs]),'accounted_cost_per_t':ci([c['accounted_cost_per_t'] for c in costs])})
    recommendations=[]
    # Retain old total-haul targets; separately demonstrate material-specific acceptance.
    goals=[{'total_tons':t} for t in [100000,150000,200000,210000]]+[{'coal_tons':30000,'spoil_tons':60000},{'coal_tons':50000,'spoil_tons':90000}]
    for factor in [.5,1,2]:
        fees={**params,'vehicle_fee_per_hour':10*factor}
        for goal in goals:
            candidates=[]
            for (name,policy),rr in groups.items():
                if all(r['audit']['passed'] and all(r['kpi'][k]>=v for k,v in goal.items()) for r in rr):
                    cs=[operating_cost(r,fees)['total_accounted_cost'] for r in rr]
                    candidates.append({'scenario_id':name,'policy':policy,'mean_accounted_cost':sum(cs)/len(cs),'mean_total_tons':sum(r['kpi']['total_tons'] for r in rr)/len(rr),'mean_coal_tons':sum(r['kpi']['coal_tons'] for r in rr)/len(rr),'mean_spoil_tons':sum(r['kpi']['spoil_tons'] for r in rr)/len(rr)})
            recommendations.append({'vehicle_fee_multiplier':factor,'goal':goal,'selected':min(candidates,key=lambda x:x['mean_accounted_cost']) if candidates else None,'criterion':'all 20 seeds satisfy replay and every specified task target; minimize accounted total cost'})
    violations=Counter(v['kind'] for r in d['runs'] for v in r['audit']['violations'])
    result={'schema':'expanded-mine-cost.v2','accounted_cost_parameters':params,'empirical_enterprise_prices':False,'omitted_components':['maintenance','equipment_depreciation','shovel_capacity_cost','swap_station_capacity_cost','conveyor_system'],'resource_scenarios':summary,'recommendations':recommendations,'formal_resource_audit_passed':sum(r['audit']['passed'] for r in resources),'formal_resource_count':660,'extra_audit_passed':sum(r['audit']['passed'] for r in d['runs'] if r['scenario_id'] not in d['configuration_grid']),'total_audit_passed':sum(r['audit']['passed'] for r in d['runs']),'audit_violation_kinds':dict(violations),'material_goals_are_postprocessing_examples_not_additional_simulations':True}
    (W/'results/cost_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['resource_scenarios','recommendations']},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
