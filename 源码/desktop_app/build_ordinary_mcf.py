"""Stage the ordinary-road controller and its independently reviewed runner."""
from pathlib import Path
from shutil import copy2

from core import read, sha, write
from traffic_runtime import ROOT

WORKSPACE = Path(__file__).resolve().parent.parent
POINT = 'research_ordinary_eta_demand_20261201'
SELECTIVE = 'research_selective_wait_20261130'
FILES = {
    POINT: ['point_slots.py', 'run_point.py', 'plan.json'],
    'research_ordinary_shovel_slots_20261201': ['slots.py', 'run_slots.py'],
    'research_ordinary_shovel_guard_20261201': ['shovel_guard.py', 'run_guard.py'],
    'research_ordinary_eta_cpsat_20261201': ['dispatch.py', 'campaign.py'],
    SELECTIVE: ['selective.py', 'run_study.py'],
    'research_short_batch_20261119': ['microbatch.py', 'experiment.py'],
    'research_ordinary_roads_20261119': ['scenario.py'],
    'research_immediate_mcf_20261119': ['immediate.py'],
    'research_dispatch_cycle_20261119': ['analyze.py'],
}


def stage():
    point = read(WORKSPACE / POINT / 'plan.json')
    archives = read(WORKSPACE / SELECTIVE / 'plan.json')
    if any(sha(WORKSPACE / POINT / name)!=digest for name,digest in point['sources'].items()):
        raise ValueError('到铲预测归档与算法实现不一致')
    if sha(WORKSPACE / SELECTIVE / 'selective.py')!=archives['implementation']:
        raise ValueError('选择性等待实施摘要不一致')
    manifest={}
    for folder,names in FILES.items():
        for name in names:
            source=WORKSPACE/folder/name
            dest=ROOT/folder/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            if name=='microbatch.py':
                code=source.read_text(encoding='utf8')
                lines=code.splitlines(keepends=True)
                key=next(i for i,line in enumerate(lines) if line.startswith('SOURCE = Path('))
                weights=Path(lines[key].split('Path("',1)[1].split('")',1)[0])
                if sha(weights)!=archives['guard_source']:
                    raise ValueError('冻结权重与档案摘要不一致')
                frozen=ROOT/'ordinary_mcf_selection.json'
                copy2(weights,frozen)
                manifest[frozen.name]=sha(frozen)
                lines[key]='SOURCE = HERE.parent / "ordinary_mcf_selection.json"\n'
                dest.write_text(''.join(lines),encoding='utf8')
            elif name=='dispatch.py':
                # The shipped controller uses MCF. Defer the CP-SAT import used
                # by a sibling research method so it adds no runtime dependency here.
                code=source.read_text(encoding='utf8')
                code=code.replace('from ortools.sat.python import cp_model\n','',1)
                needle='    model = cp_model.CpModel()'
                if code.count(needle)!=1:
                    raise ValueError('无法定位备用求解器的可选依赖')
                dest.write_text(code.replace(needle,'    from ortools.sat.python import cp_model\n'+needle),encoding='utf8')
            else:
                copy2(source,dest)
            manifest[dest.relative_to(ROOT).as_posix()]=sha(dest)
    write(ROOT/'ordinary_mcf_manifest.json',manifest)


if __name__=='__main__':
    stage()
