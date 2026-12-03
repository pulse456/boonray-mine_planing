"""Report stage outcomes without upgrading validation to confirmatory evidence."""
from pathlib import Path
from collections import defaultdict
import hashlib,json,statistics,math
import numpy as np
from scipy.stats import t,ttest_1samp
from study import read,write,cost,cid,POLICIES
W=Path(__file__).resolve().parent
NAMES={'fixed_0p050':'固定MCF','ss_ambc':'原SS-AMBC','d3qn_mcf':'冻结D3QN-MCF',
       'd3qn_retrained':'同预算重训D3QN','ss_d3qn_a':'增强版A','ss_d3qn_b':'增强版B'}

def stat(xs):
    xs=np.asarray(xs,dtype=float);n=len(xs);mean=float(xs.mean())
    half=float(t.ppf(.975,n-1)*xs.std(ddof=1)/math.sqrt(n)) if n>1 else 0.
    return {'n':n,'mean':mean,'ci95':[mean-half,mean+half]}

def holm(records):
    previous=0.
    for rank,x in enumerate(sorted(records,key=lambda x:x['p_raw'])):
        previous=max(previous,min(1.,(len(records)-rank)*x['p_raw']))
        x['p_holm']=previous

def main():
    selection=read(W/'results/selection.json')
    formal=W/'results/confirmation/completed.json'
    is_formal=formal.exists()
    rows=read(formal if is_formal else W/'results/validation/completed.json')['runs']
    input_run_count=len(rows)
    if not is_formal:
        labels={p:(p if p in ['fixed_0p050','ss_ambc','d3qn_mcf'] else
                   f"{p}_{selection['selected'][p]['model_seed']}" if selection['selected'].get(p) else None) for p in POLICIES}
        rows=[dict(r,analysis_policy=p) for p,label in labels.items() for r in rows if r['label']==label]
    else:rows=[dict(r,analysis_policy=r['parameters']['policy']) for r in rows]
    groups=defaultdict(dict)
    for p in POLICIES:
        configs=sorted({cid(r['parameters']) for r in rows if r['analysis_policy']==p},key=lambda x:tuple(map(int,x.split('/'))))
        for c in configs:
            rr=[r for r in rows if r['analysis_policy']==p and cid(r['parameters'])==c]
            metrics={key:stat([r['kpi'][key] for r in rr]) for key in ['total_tons','coal_tons','spoil_tons','avg_shovel_utilization_pct',
                    'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','batch_count','load_queue_min','swap_queue_min']}
            metrics['unit_cost']=stat([cost(r)/r['kpi']['total_tons'] for r in rr])
            groups[c][p]={'passed':sum(r['physical_audit']['passed'] for r in rr),'n':len(rr),'metrics':metrics}
    comparisons=[('ss_d3qn_a','d3qn_retrained'),('ss_d3qn_b','ss_d3qn_a'),
                 ('ss_d3qn_a','fixed_0p050'),('ss_d3qn_b','fixed_0p050'),('ss_d3qn_b','d3qn_retrained')]
    tests=[]
    for c in groups:
        for a,b in comparisons:
            left={r['parameters']['seed']:r for r in rows if cid(r['parameters'])==c and r['analysis_policy']==a}
            right={r['parameters']['seed']:r for r in rows if cid(r['parameters'])==c and r['analysis_policy']==b}
            seeds=sorted(left.keys() & right.keys())
            if not seeds:continue
            delta=[left[s]['kpi']['total_tons']-right[s]['kpi']['total_tons'] for s in seeds]
            gain=[100*(left[s]['kpi']['total_tons']/right[s]['kpi']['total_tons']-1) for s in seeds]
            pval=float(ttest_1samp(delta,0).pvalue) if np.std(delta)>0 else 1. if not any(delta) else 0.
            tests.append({'configuration':c,'left':a,'right':b,'difference_t':stat(delta),'relative_gain_pct':stat(gain),'p_raw':pval})
    holm(tests)
    out={'stage':'confirmation' if is_formal else 'validation_only','runs':len(rows),'input_candidate_run_count':input_run_count,'groups':groups,
         'selection':selection,'paired_comparisons':tests,'holm_family':'all available five predeclared comparisons across six configurations',
         'all_seed_runs_of_selected_models_retained':True,'all_candidate_results_archived':True,'not_physical_capacity_or_enterprise_cost':True}
    write(W/'results/analysis.json',out)
    lines=['# SS-AMBC增强实现与阶段结果报告','',
           '## 完成状态','',f"当前结果阶段：{'独立20种子正式比较' if is_formal else '仅5种子验证与模型筛选，不能作为确认性结论'}。",'',
           f"是否通过进入正式比较的闸门：{selection['proceed_to_confirmation']}。",'',
           '本轮采用统一因果决策时钟、公共保守承诺日历和改正后的转移日志；不能与V6数值直接相减并归因于新算法。','',
           '## 冻结筛选结果','', '```json',json.dumps(selection['gates'],ensure_ascii=False,indent=2),'```','',
           '## 同资源运输表现','', '| 资源配置 车/铲/站/名额 | 方法 | 平均运量 t | 平均利用率 % | 最低到站SOC宏均 % | 单位示例费用 | 完整执行 |',
           '|---|---|---:|---:|---:|---:|---:|']
    for c,g in groups.items():
        for p in POLICIES:
            if p not in g:continue
            x=g[p];m=x['metrics']
            lines.append(f"|{c}|{NAMES[p]}|{m['total_tons']['mean']:,.0f}|{m['avg_shovel_utilization_pct']['mean']:.2f}|{m['swap_arrival_soc_min_pct']['mean']:.3f}|{m['unit_cost']['mean']:.4f}|{x['passed']}/{x['n']}|")
    lines+=['','## 新增机制的配对差值','', '| 配置 | 比较 | 运量差均值 t | 95%区间 | 相对变化 % | Holm调整p |','|---|---|---:|---|---:|---:|']
    for x in tests:
        s=x['difference_t'];lo,hi=s['ci95']
        lines.append(f"|{x['configuration']}|{NAMES[x['left']]} − {NAMES[x['right']]}|{s['mean']:,.0f}|[{lo:,.0f}, {hi:,.0f}]|{x['relative_gain_pct']['mean']:.2f}|{x['p_holm']:.4f}|")
    lines+=['','## 结论边界','',
            '未通过筛选闸门时，按协议停止正式扩展，不以筛选后的均值或p值宣布独立验证成功。',
            '区间跨零不证明等效；完整执行是必要条件而非现场安全认证。所有失败运行均保留。',
            'B的训练资料系数校准额外开销单列；三类学习方法的训练回合和初始化数量一致，不宣称所有搜索总计算量相同。',
            '旧SS与旧D3QN均为冻结权重在共同新信息条件下的迁移，不是原文方法完整复现或原场景数值复现。',
            '费用是统一示例参数，不代表企业实际利润；未建道路容量、整站总功率与工作面配额，不据此声明全局运力上限。','']
    (W/'实现与阶段结果报告.md').write_text('\n'.join(lines),encoding='utf8')
    print(json.dumps({'stage':out['stage'],'runs':len(rows),'report':str(W/'实现与阶段结果报告.md')},ensure_ascii=False))

if __name__=='__main__':main()
