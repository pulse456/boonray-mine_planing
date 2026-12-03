"""Paired confirmation analysis; no model selection or exclusion of failures."""
from pathlib import Path
from collections import defaultdict
import itertools
import json
import math
import statistics
import numpy as np
from scipy.stats import t,ttest_1samp
from study import read,write,cid,sha

W=Path(__file__).resolve().parent
NAMES={'basic':'Basic','immediate_mcf':'立即MCF','ss_ambc':'原SS-AMBC','d3qn_mcf':'D3QN-MCF','ss_d3qn_b':'B'}


def components(r):
    k,p=r['kpi'],r['parameters'];h=p['shift_min']/60
    return (k['equivalent_energy_kwh_assumed'], k['swap_count'],
            h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station']))


def fee(r,energy=1.,swap=20.,fixed=1.):
    e,x,f=components(r)
    return energy*e+swap*x+fixed*f


def stat(xs):
    xs=list(map(float,xs));n=len(xs);m=statistics.mean(xs)
    half=float(t.ppf(.975,n-1))*statistics.stdev(xs)/math.sqrt(n) if n>1 else 0.
    return {'n':n,'mean':m,'ci95':[m-half,m+half],'min':min(xs),'max':max(xs)}


def paired(xs):
    s=stat(xs)
    s['p_raw']=float(ttest_1samp(xs,0).pvalue) if statistics.pstdev(xs)>0 else (1. if all(x==0 for x in xs) else 0.)
    return s


def holm(items,key):
    previous=0.
    for rank,x in enumerate(sorted(items,key=lambda x:x[key]['p_raw'])):
        previous=max(previous,min(1.,(len(items)-rank)*x[key]['p_raw']))
        x[key]['p_holm']=previous


def analyze():
    saved=read(W/'results/completed.json');rows=saved['runs'];d=read(W/'inputs/design.json')
    assert len(rows)==320 and saved['design_sha256']==sha(W/'inputs/design.json')
    buckets=defaultdict(list)
    for r in rows:buckets[(r['case'],cid(r['parameters']))].append(r)
    metrics=['total_tons','coal_tons','spoil_tons','avg_shovel_utilization_pct','truck_queue_min',
             'load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','swap_count',
             'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
             'batch_count','mean_batch_size','mean_batch_window_min','charging_slot_utilization_pct',
             'equivalent_energy_kwh_assumed','equivalent_kwh_per_t','return_deadline_forced_clears']
    groups=[];tests=[];price_sensitivity=[]
    for (case,config),rr in sorted(buckets.items()):
        policies=sorted({r['label'] for r in rr},key=lambda p:list(NAMES).index(p))
        main=rr[0]['group']=='main'
        g={'case':case,'config':config,'phase':'main' if main else 'pressure','methods':{}}
        mapping={}
        for policy in policies:
            pp=[r for r in rr if r['label']==policy]
            assert len(pp)==20 and {r['parameters']['seed'] for r in pp}==set(d['seeds'])
            mapping[policy]={r['parameters']['seed']:r for r in pp}
            mm={k:stat([r['kpi'].get(k,0.) for r in pp]) for k in metrics}
            mm.update(unit_cost=stat([fee(r)/r['kpi']['total_tons'] for r in pp]),
                      total_cost=stat([fee(r) for r in pp]),
                      completed_ton_km=stat([r['completed_ton_km'] for r in pp]),
                      average_completed_haul_km=stat([r['completed_ton_km']/r['kpi']['total_tons'] for r in pp]),
                      resource_wait_per_truck_min=stat([r['kpi']['truck_queue_min']/r['parameters']['truck_count'] for r in pp]),
                      full_passed=sum(r['audit']['passed'] for r in pp),
                      physical_passed=sum(r['physical_audit']['passed'] for r in pp),
                      mean_shovel_jobs={sid:statistics.mean(r['kpi']['shovel_jobs'][sid] for r in pp) for sid in pp[0]['kpi']['shovel_jobs']},
                      mean_station_services={sid:statistics.mean(r['kpi']['station_service_counts'][sid] for r in pp) for sid in pp[0]['kpi']['station_service_counts']})
            g['methods'][policy]=mm
        groups.append(g)
        left=mapping['ss_d3qn_b']
        for control in [p for p in policies if p!='ss_d3qn_b']:
            right=mapping[control];seeds=d['seeds']
            delta=lambda k:[left[s]['kpi'][k]-right[s]['kpi'][k] for s in seeds]
            record={'case':case,'config':config,'phase':g['phase'],'left':'ss_d3qn_b','right':control,
                    'tonnage':paired(delta('total_tons')),
                    'tonnage_relative_pct':stat([100*(left[s]['kpi']['total_tons']/right[s]['kpi']['total_tons']-1) for s in seeds]),
                    'coal_delta_t':stat(delta('coal_tons')),'spoil_delta_t':stat(delta('spoil_tons')),
                    'unit_cost':paired([fee(left[s])/left[s]['kpi']['total_tons']-fee(right[s])/right[s]['kpi']['total_tons'] for s in seeds]),
                    'unit_cost_relative_pct':stat([100*((fee(left[s])/left[s]['kpi']['total_tons'])/(fee(right[s])/right[s]['kpi']['total_tons'])-1) for s in seeds]),
                    'ton_km_relative_pct':stat([100*(left[s]['completed_ton_km']/right[s]['completed_ton_km']-1) for s in seeds]),
                    'soc_min_delta_pp':stat(delta('swap_arrival_soc_min_pct')),
                    'wins_tonnage':sum(left[s]['kpi']['total_tons']>right[s]['kpi']['total_tons'] for s in seeds),
                    'wins_unit_cost':sum(fee(left[s])/left[s]['kpi']['total_tons']<fee(right[s])/right[s]['kpi']['total_tons'] for s in seeds)}
            tests.append(record)
            # Mean unit-cost difference = a*energy_price + b*swap_fee + c*asset_multiplier.
            coefficients=[]
            for i in range(3):
                coefficients.append(statistics.mean(components(left[s])[i]/left[s]['kpi']['total_tons']-
                                                     components(right[s])[i]/right[s]['kpi']['total_tons'] for s in seeds))
            scenarios=[]
            for energy,swap,fixed in itertools.product(d['cost_sensitivity']['energy'],d['cost_sensitivity']['swap_service'],d['cost_sensitivity']['fixed_resource_multiplier']):
                change=statistics.mean(fee(left[s],energy,swap,fixed)/left[s]['kpi']['total_tons']-
                                       fee(right[s],energy,swap,fixed)/right[s]['kpi']['total_tons'] for s in seeds)
                scenarios.append({'energy':energy,'swap':swap,'fixed_multiplier':fixed,'mean_unit_delta':change})
            a,b,c=coefficients
            price_sensitivity.append({'case':case,'config':config,'right':control,
                 'unit_difference_coefficients':{'energy':a,'swap':b,'fixed_multiplier':c},
                 'energy_break_even_at_swap20_fixed1':-(20*b+c)/a if abs(a)>1e-12 else None,
                 'cheaper_scenarios':sum(x['mean_unit_delta']<0 for x in scenarios),'count':len(scenarios),
                 'all_scenarios':scenarios})
    assert len(tests)==11
    holm(tests,'tonnage');holm(tests,'unit_cost')
    failed=[{'case':r['case'],'label':r['label'],'config':cid(r['parameters']),'seed':r['parameters']['seed'],
             'audit':r['audit'],'physical_audit':r['physical_audit'],'replay_file':r['replay_file']} for r in rows if not r['audit']['passed']]
    result={'design_sha256':sha(W/'inputs/design.json'),'runs':320,'independent_seeds_per_method_config':20,
            'groups':groups,'comparisons':tests,'price_sensitivity':price_sensitivity,'failures':failed,
            'all_runs_in_means':True,'multiple_testing':'Holm eleven tests separately for tonnes and example unit cost',
            'reuse':'Old exploratory resource curves not pooled with confirmation; prices parameterized, no new simulations for sensitivity.'}
    write(W/'results/analysis.json',result)
    lines=['# 班末返场保护修正后的两工况配对比较','',
           '正式运行320次，20个独立配对种子。两工况100/10/5/5各比较五方法，三组压力配置只比较B与立即MCF。',
           '旧资源曲线继续作为探索性材料，不合并统计；不重训、不按新结果选模型或调参。','',
           '| 工况配置 | 方法 | 总运量t | 煤炭t | 剥离t | 铲利用率% | 每车资源等待min | 最低到站SOC均值% | 示例单位费用 | 审计 |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for g in groups:
        for p,m in g['methods'].items():
            lines.append(f"|{g['case']} {g['config']}|{NAMES[p]}|{m['total_tons']['mean']:,.0f}|{m['coal_tons']['mean']:,.0f}|{m['spoil_tons']['mean']:,.0f}|{m['avg_shovel_utilization_pct']['mean']:.2f}|{m['resource_wait_per_truck_min']['mean']:.2f}|{m['swap_arrival_soc_min_pct']['mean']:.3f}|{m['unit_cost']['mean']:.4f}|{m['full_passed']}/20|")
    lines+=['','## B的配对变化','', '| 工况配置 | 对照 | 运量差t | 95%区间t | 平均配对变化% | 运量Holm p | 单位费用变化% | 费用Holm p |','|---|---|---:|---|---:|---:|---:|---:|']
    for x in tests:
        lo,hi=x['tonnage']['ci95']
        lines.append(f"|{x['case']} {x['config']}|{NAMES[x['right']]}|{x['tonnage']['mean']:,.0f}|[{lo:,.0f}, {hi:,.0f}]|{x['tonnage_relative_pct']['mean']:.3f}|{x['tonnage']['p_holm']:.5f}|{x['unit_cost_relative_pct']['mean']:.3f}|{x['unit_cost']['p_holm']:.5f}|")
    lines+=['','区间为同种子差的t区间，百分比先逐种子计算。未以区间跨零证明等效。失败运行不剔除。单位费用为统一情景测算，不是企业报价或利润。',
            '混合工况的煤炭与剥离分开报告；总吨位和吨公里同时解释，不默认各工作面任务组成相同。','']
    (W/'两工况正式比较结果.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({'groups':len(groups),'comparisons':len(tests),'failures':len(failed)}))
    return result


if __name__=='__main__':analyze()
