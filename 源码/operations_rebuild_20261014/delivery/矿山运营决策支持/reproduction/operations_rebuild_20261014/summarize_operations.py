from pathlib import Path
from collections import defaultdict
import json,numpy as np
from operations_engine import operating_cost
from run_experiments import ci

W=Path(__file__).resolve().parent

def main():
    data=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf8'))
    assert data['run_count']==820 and data['formal_resource_run_count']==660
    rows=data['runs'];resources=[r for r in rows if r['scenario_id'] in data['configuration_grid']]
    assert len(resources)==660
    cost_params={'energy_price_per_kwh':1,'vehicle_fee_per_hour':10,'swap_service_fee_per_event':20,'currency_or_unit':'normalized accounting units'}
    groups=defaultdict(list)
    for r in resources:groups[(r['scenario_id'],r['parameters']['policy'])].append(r)
    cost_summary=[]
    for (name,policy),values in sorted(groups.items()):
        assert len(values)==20 and sorted(v['parameters']['seed'] for v in values)==list(range(20271441,20271461))
        costs=[operating_cost(r,cost_params) for r in values]
        cost_summary.append({'scenario_id':name,'policy':policy,'all_audits_passed':all(r['audit']['passed'] for r in values),
                             'audit_passed':sum(r['audit']['passed'] for r in values),'production':ci([r['kpi']['total_tons'] for r in values]),
                             'accounted_cost':ci([c['total_accounted_cost'] for c in costs]),
                             'accounted_cost_per_t':ci([c['accounted_cost_per_t'] for c in costs]),
                             'target_success_counts':{str(target):sum(r['kpi']['total_tons']>=target and r['audit']['passed'] for r in values) for target in [100000,150000,200000,210000]}})
    recommendations=[]
    for multiplier in [.5,1,2]:
        params={**cost_params,'vehicle_fee_per_hour':10*multiplier}
        for target in [100000,150000,200000,210000]:
            candidates=[]
            for (name,policy),values in groups.items():
                if all(r['audit']['passed'] and r['kpi']['total_tons']>=target for r in values):
                    costs=[operating_cost(r,params)['total_accounted_cost'] for r in values]
                    candidates.append({'scenario_id':name,'policy':policy,'mean_cost':float(np.mean(costs)),
                                       'mean_tons':float(np.mean([r['kpi']['total_tons'] for r in values]))})
            best=min(candidates,key=lambda r:r['mean_cost']) if candidates else None
            recommendations.append({'vehicle_fee_multiplier':multiplier,'target_tons':target,'selected':best,
                                    'criterion':'all 20 seeds meet target and replay; minimum accounted total cost'})
    base={p:{r['parameters']['seed']:r for r in resources if r['scenario_id']=='base' and r['parameters']['policy']==p} for p in ['basic','fixed_0p050','ss_ambc']}
    breakeven=[]
    for p in ['fixed_0p050','ss_ambc']:
        revenue=[]
        for seed,a in base[p].items():
            b=base['basic'][seed];dq=a['kpi']['total_tons']-b['kpi']['total_tons']
            dc=operating_cost(a,cost_params)['total_accounted_cost']-operating_cost(b,cost_params)['total_accounted_cost']
            if dq>0:revenue.append(dc/dq)
        breakeven.append({'policy':p,'incremental_revenue_break_even_per_t':ci(revenue)})
    result={'schema':'parameterized-operating-cost.v1','accounted_cost_parameters':cost_params,'empirical_enterprise_prices':False,
            'omitted_fee_components':['maintenance','shovels','stations','depreciation'],
            'resource_scenarios':cost_summary,'recommendations':recommendations,'break_even':breakeven,
            'formal_resource_audit_passed':sum(r['audit']['passed'] for r in resources),
            'formal_resource_count':660,'extra_audit_passed':sum(r['audit']['passed'] for r in rows if r not in resources),
            'base_paired_ss_minus_fixed':data['summaries']['base']['paired_ss_ambc_minus_fixed']}
    (W/'results/cost_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'recommendations':recommendations,'break_even':breakeven,'base_paired':result['base_paired_ss_minus_fixed']},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
