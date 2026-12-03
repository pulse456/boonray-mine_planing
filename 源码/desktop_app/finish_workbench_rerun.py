"""Check the completed batch, export the results, then record the actual replay."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import time

from core import read, sha, stamp, write
from rerun_workbench import OUT, ROOT
from summarize_workbench_rerun import all_present, publish


def complete_small_example(out):
    from core import Project
    from locations import PROJECTS_HOME
    from shovel_mobility import KEY

    project = Project(PROJECTS_HOME/'煤剥混合_铲位样例重跑_20261202/project.json',recover=False)
    path = next((project.root/'campaigns').glob('*.json'))
    batch = read(path)
    records = []
    for row in batch['rows']:
        job = read(project.root/'jobs'/f'{row["run_id"]}.json')
        if job['state'] != 'succeeded':
            raise ValueError(f'Small shovel-position example is {job["state"]}: {job["id"]}')
        result = read(project.path(job['output']))
        replay = project.path(result['replay_file'])
        if sha(replay)!=result['replay_sha256'] or result['computation_signature']!=row['signature']:
            raise ValueError('Small example replay and run parameters do not match')
        expected = batch['reference_tons'][str(row['scenario'].get(KEY,0))]
        records.append(dict(scenario=row['scenario'],run_id=job['id'],audit=result['audit']['passed'],
                            reproduced_tons=result['kpi']['total_tons']==expected,previous_tons=expected,
                            kpi=result['kpi'],replay=str(replay),replay_sha256=result['replay_sha256']))
        row['state']='succeeded'
    batch['state']='complete'
    write(path,batch)
    write(out/'16车铲位样例复算.json',dict(created=stamp(),runs=records))
    return len(records)


def verify_paper_archive(out, filename):
    base=ROOT/'experiment_protocol_20261023'
    index=base/'baseline_registry.json'
    entries=read(index)['entries']
    expected={Path(row[name]):row[f'{name}_sha256'] for row in entries for name in ('source','replay')}
    sys.path.insert(0,str(base))
    from portable_archive import frozen_path
    hashes={}
    issues=[]
    for path,digest in sorted(expected.items()):
        relocated=frozen_path(path)
        if not relocated.is_file():
            issues.append(dict(path=str(path),error='missing'))
            continue
        actual=sha(relocated)
        hashes[str(path)]=actual
        if actual!=digest:
            issues.append(dict(path=str(path),error='different sha256',expected=digest,actual=actual))
    document=dict(checked_at=stamp(),registered_runs=len(entries),files=len(expected),verified=len(hashes),
                  issues=issues,registry_sha256=sha(index),protocol_sha256=sha(base/'protocol.json'),hashes=hashes)
    baseline=out/'论文冻结归档_续跑前校验.json'
    if filename=='论文冻结归档_完成时校验.json' and baseline.is_file():
        start=read(baseline)
        fields=('registry_sha256','protocol_sha256','hashes','issues')
        document['matches_pre_run']=all(document[k]==start[k] for k in fields)
    write(out/filename,document)
    return document


def retry_failed(out, identities, workers):
    manifest=out/'manifest.json'
    driver=Path(__file__).with_name('rerun_workbench.py')
    wanted=set(identities)
    jobs=[row for row in read(manifest)['jobs'] if row['id'] in wanted]
    if {j['id'] for j in jobs}!=wanted:
        raise ValueError('Failed run is absent from the recorded experiment manifest')

    def run(job):
        identity=job['id']
        log=out/'logs'/f'{identity}.log'
        with log.open('ab') as handle:
            handle.write(f'\nRun retry {stamp()}\n'.encode('utf-8'))
            return subprocess.run(
                [sys.executable,'-B','-X','utf8',str(driver),'--one',str(manifest),identity],
                stdout=handle,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,
            ).returncode

    with ThreadPoolExecutor(max_workers=workers) as executor:
        codes=list(executor.map(run,jobs))
    return jobs,codes


def complete(out, workers):
    from summarize_workbench_rerun import CAMPAIGN, REPLAY_PROJECT
    campaign=read(REPLAY_PROJECT/'campaigns'/f'{CAMPAIGN}.json')
    state_path=out/'交付进度.json'
    stage='运行与审计'

    def status(**fields):
        write(state_path,dict(updated=stamp(),stage=stage,**fields))

    main_ready=False
    while True:
        states=[read(REPLAY_PROJECT/'jobs'/f'{r["run_id"]}.json')['state'] for r in campaign['rows']]
        if any(s in ('failed','interrupted','canceled') for s in states):
            raise RuntimeError(f'Some 100-truck jobs did not finish: {states}')
        if not main_ready and all(s=='succeeded' for s in states):
            summary=publish(out,primary_only=True)
            print('Primary comparison ready',summary,flush=True)
            main_ready=True
        existing=list((out/'runs').glob('*/result.json'))
        progress=read(out/'progress.json')
        planned=sum(progress['planned'].values())
        done=sum(progress['completed'].values())
        failed=len(progress['failed'])
        if done+failed==planned and failed:
            stage='重试失败的计算入口'
            status(completed=done,attempted=planned,failed=progress['failed'])
            jobs,codes=retry_failed(out,progress['failed'],workers)
            progress['failed']=[]
            for job,code in zip(jobs,codes):
                if code:
                    progress['failed'].append(job['id'])
                else:
                    group=job['family']
                    progress['completed'][group]=progress['completed'].get(group,0)+1
            progress['updated']=stamp()
            write(out/'progress.json',progress)
            if progress['failed']:
                status(completed=sum(progress['completed'].values()),attempted=planned,failed=progress['failed'])
                raise RuntimeError('Some experiment entry points still fail, see the rerun log')
        if main_ready and len(existing)==planned and all_present(out):
            break
        status(completed=len(existing)+(len(states) if main_ready else 0),planned=planned+len(states),
               computation_errors=progress['failed'])
        time.sleep(30)
    stage='校验并导出完整结果'
    status()
    result=publish(out)
    result['engineering_examples']=complete_small_example(out)
    archive=verify_paper_archive(out,'论文冻结归档_完成时校验.json')
    result['paper_archive']=dict(registered=archive['registered_runs'],checked=archive['verified'],
                                 issues=len(archive['issues']),unchanged=archive.get('matches_pre_run'))
    print('Experiments verified',result,flush=True)
    stage='录制并核验配音视频'
    status(**result)
    module=Path(__file__).with_name('record_workbench_rerun.py')
    command=[sys.executable,'-X','utf8',str(module),'--out',str(out)]
    attempt=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace')
    log=attempt.stdout+attempt.stderr
    has_narration=attempt.returncode==0
    if not has_narration:
        subtitle_attempt=subprocess.run(command+['--subtitles-only'],capture_output=True,
                                        text=True,encoding='utf-8',errors='replace')
        log+='\n--- 中文字幕版本 ---\n'+subtitle_attempt.stdout+subtitle_attempt.stderr
        attempt=subtitle_attempt
    (out/'录制日志.txt').write_text(log,encoding='utf-8')
    if attempt.returncode:
        status(**result,video_error='录制日志.txt')
        raise RuntimeError('Native recording or narration failed, see 录制日志.txt')
    stage='完成' if has_narration else '已导出实验结果，配音待补录'
    status(**result,recording=attempt.stdout.strip().splitlines()[-1],narration=has_narration)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=OUT)
    p.add_argument('--workers',type=int,default=8)
    opts=p.parse_args()
    complete(opts.out,opts.workers)
