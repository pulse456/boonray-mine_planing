"""Freeze exploration-only comparison cases, explicitly retaining unmet targets."""
import json
from pathlib import Path
from study import read, rid, params

W=Path(__file__).resolve().parent
assert not (W/'results/confirmation/manifest.json').exists()
p=W/'results/selection.json';d=read(p)
for x in d['selection']:
    x['reference_target_met']=True
    x['selection_role']='target-qualified exploration case'
for goal in d['unmet_targets']:
    eligible=[x for x in d['screen_summary'] if x['resource'][1]==goal['shovels'] and x['pass']==5]
    best=min(eligible,key=lambda x:(-x['u'],x['cost_per_t']))
    n,s,w,b=best['resource']
    d['selection'].append({**goal,'configuration':params(n,s,w,b),'screen':best,
      'reference_target_met':False,'selection_role':'highest-utilization fully audited exploration case; target not attained',
      'selection_objective':'compare strategy/resource boundary without relabeling unmet target as achieved'})
d['configurations']=list({rid(x['configuration']):x['configuration'] for x in d['selection']}.values())
d['comparison_configurations_complete']=True
d['selection_amendment']='Before independent confirmation: retain unmet 80%/20-shovel goal and compare highest-utilization 5/5-complete exploration case. No policy, model, target or denominator changed.'
p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'cases':len(d['configurations']),'unmet_targets':d['unmet_targets'],'fallback':d['selection'][-1]},ensure_ascii=False))
