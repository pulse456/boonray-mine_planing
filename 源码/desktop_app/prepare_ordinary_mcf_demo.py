"""Publish a replay comparison project from the six checked study archives."""
from pathlib import Path
from shutil import copytree, copy2
from uuid import uuid4

from core import ASSETS, Project, read, sha, write
from locations import PROJECTS_HOME
from ordinary_mcf import CONTROL, PRESET
from traffic_runtime import audit_file, inputs, result_record, scenario_revision, zip_read


def prepare():
    source=Project(PROJECTS_HOME/'煤剥混合_V5道路规则示例/project.json',recover=False)
    revision=scenario_revision(source,PRESET)
    home=PROJECTS_HOME/'煤剥混合_到铲预测配对_20261201'
    if home.exists():
        raise FileExistsError(home)
    copytree(source.root/'models',home/'models')
    for key in ('jobs','runs','evaluations','reports','cache'):
        (home/key).mkdir()
    p=home/'project.json'
    meta=dict(source.meta,id=uuid4().hex,name=home.name,current_revision=revision,
              last_result=None,custom_incidents=[])
    write(p,meta)
    project=Project(p)
    archive=read(ASSETS/'study_archive/traffic_dispatch_matrix.json')
    workspace=Path(__file__).resolve().parent.parent
    plan=read(workspace/'research_ordinary_eta_demand_20261201/plan.json')
    for key,folder,method in ((CONTROL,'research_selective_wait_20261130','selective'),
                              (PRESET,'research_ordinary_eta_demand_20261201',PRESET)):
        cell=next(z for z in archive['cells'] if z['method']==method)
        for row in cell['records']:
            seed=row['seed']
            run_file=workspace/folder/'runs'/f'{method}_{seed}.json.gz'
            if sha(run_file)!=row['digest']:
                raise ValueError(f'演示回放来源摘要已改变：{seed}')
            identifier=f'archive_{method}_{seed}'
            dest=home/'runs'/identifier/'replay.json.gz'
            dest.parent.mkdir()
            copy2(run_file,dest)
            data=zip_read(dest)
            review=audit_file(dest,key,data,model_dir=project.model_dir(revision))
            if not review['passed']:
                raise ValueError(f'演示回放复核失败：{seed}')
            opts=inputs(project,revision,dict(preset=PRESET,seed=seed,truck_count=100,shift_min=1260))
            result=result_record(project,revision,identifier,dest,data,dict(opts,preset=key),review,archived=True)
            write(dest.with_name('result.json'),result)
            if key==PRESET:
                project.meta['last_result']=dest.with_name('result.json').relative_to(home).as_posix()
    project.meta['research_scenario']=inputs(project,revision,dict(preset=PRESET,seed=plan['seeds'][0],truck_count=100,shift_min=1260))
    project.save()
    print(str(p),flush=True)


if __name__=='__main__':
    prepare()
