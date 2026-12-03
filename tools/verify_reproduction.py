"""Check the relocated mine project, all saved replays and frozen baselines."""
from pathlib import Path
import json,sys
root=Path(__file__).resolve().parents[1]
target=root/'.release-cache/verify-reproduction.json'
target.parent.mkdir(exist_ok=True)
sys.path.insert(0,str(root/'源码/desktop_app'))
from core import Project,read,sha
from rerun_catalog import RerunCatalog
from vehicle_conditions import load_groups,estimate,DEFAULT
from finish_workbench_rerun import verify_paper_archive

p=Project(root/'工作台/项目数据/煤剥混合_定点填坑_20261106/project.json',recover=False)
groups=load_groups(p,read(p.model_dir()/'mine.json'))
assert len(groups)==5 and sum(len(g['roads']) for g in groups)==546
assert all(abs(r['grade_pct'])<=2 for r in next(g for g in groups if g['code']=='G03')['roads'])
r=next(r for g in groups for r in g['roads'] if r['key']=='S00208@240 / AB')
assert abs(estimate(r,DEFAULT,0)['speed_kmh']-30.02)<.1
a=RerunCatalog()
assert len(a.rows)==696
families={}
for row in a.rows.values():
    assert a.find(a.entry(row)) is not None
    replay=a.replay(row,row['method'])
    replay.verify()
    assert replay.file.is_relative_to(root/'工作台') and replay.mine.is_relative_to(root)
    family=row['family']; families[family]=families.get(family,0)+1
assert len(families)==6
freeze=verify_paper_archive(target.parent,'verify-frozen-baseline.json')
assert freeze['verified']==242 and not freeze['issues']
asset=root/'工作台/程序/矿山运营决策工作台_V5_4_0/assets'
src=root/'源码/desktop_app/assets'
names=('manifest.json','calculation_manifest.json','mixed_policy.json','spoil_policy.json','vehicle_curve_evidence.json')
assert all(sha(asset/n)==sha(src/n) for n in names)
out=dict(passed=True,version='5.4.0',condition_groups=len(groups),directed_roads=546,verified_replays=len(a.rows),
         replay_families=families,frozen_source_and_replays=freeze['verified'],runtime_assets_verified=len(names),new_simulations=0)
target.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False))
