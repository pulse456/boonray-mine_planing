"""Read-only, targeted inspection of historical scheduling archives."""
from pathlib import Path
import json
import zipfile

ROOT = Path('D:/boonray_codex_worktrees/5931/boonray')
THESIS = Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def overview(value, depth=0):
    if isinstance(value, dict):
        return {k: overview(v, depth+1) for k,v in list(value.items())[:35]} if depth < 2 else list(value)[:30]
    if isinstance(value, list):
        return {'length': len(value), 'first': overview(value[0], depth+1) if value else None}
    return value

paths = [
    ROOT/'real_mine_reconstruction/outputs/layer12_robust_confirmation_20272901_20272920_v2.json',
    ROOT/'operations_rebuild_20261014/results/operating_experiments.json',
    ROOT/'mine_map_v2_20261019/results/operating_experiments.json',
    THESIS/'六策略独立元启发式比较_20261021/实验归档/formal/mixed.json',
    THESIS/'煤剥混合生产优先与任务延续改进_20261022/实验归档/r14/completed.json',
    THESIS/'R14冻结参数全剥离直接验证_20261022/实验归档/completed.json',
]
for path in paths:
    if path.exists():
        print(json.dumps({'path':str(path), 'overview':overview(read(path))}, ensure_ascii=False))
for name in ['operations_rebuild_20261014','mine_map_v2_20261019']:
    for rel in ['delivery','figures','software_build','portable_case']:
        p=ROOT/name/rel
        if p.exists():
            print(json.dumps({'directory':str(p),'children':[x.name for x in p.iterdir()]},ensure_ascii=False))
for folder in ['扩展矿区参数复用与论文更新_20261019','线性充电与资源配置研究_20261020','纯剥离工况与Basic压力测试_20261020','混合工况电铲扩容实验_20261020','联合扩容与RH-ALNS五策略实验_20261020','SS-AMBC融合D3QN改进验证_20261020']:
    p=THESIS/folder
    for z in p.glob('*.zip'):
        with zipfile.ZipFile(z) as f:
            entries=f.namelist()
            result_entries=[s for s in entries if any(q in s.replace('\\','/').lower() for q in ['/results/','/replays/','/user_results/'])]
            print(json.dumps({'zip':str(z),'entries':len(entries),'embedded_results':len(result_entries),'result_examples':result_entries[:3], 'top':sorted(set(s.split('/')[0] for s in entries))[:15]},ensure_ascii=False))
