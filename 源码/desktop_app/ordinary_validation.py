"""Complete the authorized validation pairs without changing prior archives."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copy2
from statistics import mean
import subprocess
import sys

from core import ASSETS, Project, read, sha, write
from locations import PROJECTS_HOME
from ordinary_mcf import CONTROL, CONTROL_LABEL, LABEL, PRESET, engine
from research_matrix import archive_record
from traffic_runtime import ROOT, audit_file, load_engine, result_record, zip_read

WORKSPACE=Path(__file__).resolve().parent.parent
STUDY=WORKSPACE/'research_selective_wait_20261130'
VALIDATION=PROJECTS_HOME/'煤剥混合_到铲预测验证_20261201'
ASSET=ASSETS/'study_archive/ordinary_validation_matrix.json'
PAIR_FIELDS=('parameters','source_sha256','manifest','launch_schedule_s','guard_assumptions',
             'stage_settings','trucks','shift_min','case','seed','payload_fraction',
             'case_definition','traffic_mode','run_config','road_scenario','config_sha256')


def source_hash():
    return read(STUDY/'plan.json')['implementation']


def compatible(reference,candidate):
    return (candidate.get('method')=='selective' and candidate.get('study_sha256')==source_hash()
            and all(reference.get(key)==candidate.get(key) for key in PAIR_FIELDS)
            and not candidate['parameters']['uncertainty']['risk_events'])


def run_control(seed,path):
    load_engine()
    engine()
    from selective import run
    from selective import HERE, SOURCE
    plan=read(STUDY/'plan.json')
    if sha(HERE/'selective.py')!=plan['implementation'] or sha(SOURCE)!=plan['guard_source']:
        raise ValueError('选择性等待实现或冻结权重与原归档不一致')
    run(seed,path,100,1260)


def candidates(seeds):
    result={seed:set() for seed in seeds}
    for folder in ('runs','preflight'):
        for p in (STUDY/folder).glob('*.json.gz'):
            raw=zip_read(p)
            if raw['seed'] in result:
                result[raw['seed']].add(p)
    for p in PROJECTS_HOME.glob('*/runs/*/result.json'):
        saved=read(p)
        params=saved.get('parameters',{})
        if params.get('preset')!=CONTROL or params.get('seed') not in result:
            continue
        root=p.parents[2]
        replay=(root/saved['replay_file']).resolve()
        if replay.is_relative_to(root) and replay.is_file() and sha(replay)==saved['replay_sha256']:
            result[params['seed']].add(replay)
    return result


def paired_data(record,data):
    k=record['kpi']
    return dict(seed=data['seed'],total_tons=k['total_tons'],coal_tons=k['coal_tons'],
                spoil_tons=k['spoil_tons'],loading_wait_truck_min=k['loading_wait_truck_min'],
                total_wait_truck_min=k['total_wait_truck_min'],returned=k['returned'],
                audit_passed=record['audit']['passed'])


def matrix_entry(record,data,path):
    info=paired_data(record,data)
    row=archive_record(data,record['audit'],info,sha(path),path)
    # The software audit stores rolled-up errors under a single key.
    row['violations']=record['audit']['violation_count']
    row['diagnostics']=dict(waiting=info['total_wait_truck_min'],loading_wait=info['loading_wait_truck_min'],
                            returned=info['returned'],home_soc=record['kpi']['min_home_soc'])
    return row


def prepare():
    prior=read(WORKSPACE/'experiment_protocol_20261023/protocol.json')
    seeds=prior['validation_seeds']
    project=Project(VALIDATION/'project.json',recover=False)
    revision=project.current_revision
    saved=read(VALIDATION/'reports/到铲预测与车流MCF_验证班次汇总.json')
    if saved['seeds']!=seeds or saved['resources']!=prior['resources']:
        raise ValueError('验证班次与协议的资源或种子不一致')
    existing={r['parameters']['seed']:r for r in project.results() if r['parameters']['preset']==PRESET}
    if sorted(existing)!=seeds:
        raise ValueError('软件缺少新方法的验证原始运行')
    found=candidates(seeds)
    references={}
    for seed,r in existing.items():
        path=project.path(r['replay_file'])
        row=next(z for z in saved['rows'] if z['seed']==seed)
        if sha(path)!=r['replay_sha256'] or row['replay_sha256']!=r['replay_sha256']:
            raise ValueError(f'验证回放摘要不相符：{seed}')
        raw=zip_read(path)
        if (raw['seed']!=seed or raw['method']!=PRESET or raw['road_scenario']!='ordinary'
                or raw['parameters']['uncertainty']['risk_events']):
            raise ValueError(f'验证回放工况不符：{seed}')
        references[seed]=(r,path,{k:raw[k] for k in PAIR_FIELDS},matrix_entry(r,raw,path))
    del raw
    sources={}
    for seed in seeds:
        reference=references[seed][2]
        reused=next((p for p in sorted(found[seed]) if compatible(reference,zip_read(p))),None)
        sources[seed]=reused
    print('reused',{s:str(p) for s,p in sources.items() if p},'missing',[s for s,p in sources.items() if not p],flush=True)

    def work(seed):
        r,_,reference,_=references[seed]
        folder=VALIDATION/'runs'/f'validation_selective_{seed}'
        folder.mkdir(exist_ok=True)
        path=folder/'replay.json.gz'
        reused=sources[seed]
        if not path.exists():
            if reused:
                copy2(reused,path)
            else:
                logfile=VALIDATION/'jobs'/f'validation_selective_{seed}.log'
                with logfile.open('a',encoding='utf8') as out:
                    subprocess.run([sys.executable,'-B','-X','utf8',str(Path(__file__)),
                                    'simulate-control',str(seed),str(path)],stdout=out,stderr=out,check=True)
        raw=zip_read(path)
        if not compatible(reference,raw):
            raise ValueError(f'同种子的地图、工况、波动或保护条件不一致：{seed}')
        existing_record=folder/'result.json'
        if existing_record.is_file():
            record=read(existing_record)
            if sha(path)!=record['replay_sha256'] or record['parameters']['preset']!=CONTROL:
                raise ValueError(f'已保存对照摘要不一致：{seed}')
        else:
            verdict=audit_file(path,CONTROL,raw,model_dir=project.model_dir(revision))
            opts=dict(r['parameters'],preset=CONTROL)
            record=result_record(project,revision,folder.name,path,raw,opts,verdict,archived=bool(reused))
            record['study_source']='五种子验证对照 · '+('复用兼容归档' if reused else '补齐缺失班次')
            record['matched_eta_run_id']=r['run_id']
            write(existing_record,record)
        print(seed,record['kpi']['total_tons'],record['kpi']['returned'],record['audit']['passed'],flush=True)
        return record,path,{'seed':seed},matrix_entry(record,raw,path)

    with ThreadPoolExecutor(max_workers=4) as executor:
        controls=dict(zip(seeds,executor.map(work,seeds)))

    cells=[]
    for label,method,entries in ((CONTROL_LABEL,'selective',controls),(LABEL,PRESET,references)):
        cells.append(dict(road='ordinary',method=method,label=label,context='五个验证种子',
                          records=[entries[s][3] for s in seeds]))
    report_rows=[]
    for seed in seeds:
        old,apath,braw,_=controls[seed]
        new,bpath,nraw,_=references[seed]
        base=paired_data(old,braw)
        eta=paired_data(new,nraw)
        change={k:eta[k]-base[k] for k in ('total_tons','loading_wait_truck_min','total_wait_truck_min','returned')}
        report_rows.append(dict(seed=seed,selective=base,eta=eta,difference=change,
                                control_replay=str(apath),control_sha256=sha(apath),
                                eta_replay=str(bpath),eta_sha256=sha(bpath)))
    summary={k:mean(r['difference'][k] for r in report_rows) for k in report_rows[0]['difference']}
    report={'road_scenario':'ordinary','case':'mixed','resources':prior['resources'],
            'validation_seeds':seeds,'reused':[s for s,p in sources.items() if p],
            'added':[s for s,p in sources.items() if not p],'rows':report_rows,'mean_difference':summary}
    write(VALIDATION/'reports/到铲预测与选择性等待_五个验证班次配对.json',report)
    write(ASSET,dict(schema='traffic-dispatch-matrix.v1',resources=prior['resources'],
                     noise=prior['joint_noise_spec'],seeds=seeds,cells=cells))
    print(summary,flush=True)


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='simulate-control':
        run_control(int(sys.argv[2]),Path(sys.argv[3]))
    else:
        prepare()
