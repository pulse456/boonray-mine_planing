"""Replay the workbench's experiment designs into an isolated output directory."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from time import monotonic

from core import ASSETS, read, sha, stamp, write
from locations import PROJECTS_HOME, SOFTWARE_HOME


ROOT = Path(__file__).resolve().parents[1]
JOINT = ROOT / 'mine_operations_v12_joint_20261021'
ARCHIVES = ASSETS / 'study_archive'
OUT = SOFTWARE_HOME / '运营实验重跑_20261202'
V12 = 'resource'
RECOVERY = 'recovery'
TRAFFIC = 'traffic'
LOCAL = 'local_traffic'
PROTOCOL = read(ROOT / 'experiment_protocol_20261023/protocol.json')
REPLAY_PROJECT = PROJECTS_HOME / '煤剥混合_工作台实验重跑_20261202'


def key(row):
    return row['case'], tuple(row['job']['configuration']), row['label'], row['parameters']['seed']


def recipe(method, road, scenario):
    if scenario or method == 'coal_spoil_guard':
        return ('research_coal_spoil_guard_20261130', 'refinement', 'simulate', 'challenge')
    if method == 'narrow_aware':
        return ('research_narrow_adaptive_20261130', 'narrow_study', 'simulate', 'method')
    if method == 'point_demand_mcf':
        return ('research_ordinary_eta_demand_20261201', 'run_point', 'simulate', 'short')
    if method == 'selective':
        return ('research_selective_wait_20261130', 'selective', 'run', 'standard')
    if method in ('fixed', 'd3qn'):
        return ('research_short_batch_20261119', 'microbatch', 'run', 'method')
    if road == 'ordinary':
        return ('research_ordinary_roads_20261119', 'scenario', 'run', 'road')
    if method == 'mcf':
        return ('research_immediate_mcf_20261119', 'immediate', 'run', 'standard')
    if method in ('dispatch', 'full'):
        return ('research_dispatch_cycle_20261119', 'cycle', 'run', 'method')
    raise ValueError(f'No replay recipe for {method}, {road}, {scenario}')


def plan():
    resources = read(ARCHIVES / 'resource_matrix.json')
    by_key = {}
    for rel, digest in resources['decision_sources'].items():
        p = JOINT / rel
        if sha(p) != digest:
            raise ValueError(f'Resource source checksum differs: {p}')
        for record in read(p)['runs']:
            token = key(record)
            if token in by_key:
                raise ValueError(f'Resource run has a duplicate key: {token}')
            by_key[token] = record
    for cell in resources['cells']:
        for entry in cell['entries']:
            token = cell['case'], tuple(cell['configuration']), cell['method'], entry['seed']
            record = by_key.pop(token)
            if record['joint_noise_spec'] != PROTOCOL['joint_noise_spec']:
                raise ValueError(f'Resource run uses a different routine noise protocol: {token}')
            c, cfg, m, s = token
            yield dict(id='-'.join(map(str, (V12, c, *cfg, m, s))), family=V12, case=c,
                       design=record['job'], parent_model=record['model_sha256'], old=entry)
    if by_key:
        raise ValueError('Unmatched archived resource runs')

    traffic = read(ARCHIVES / 'traffic_dispatch_matrix.json')
    validation = read(ARCHIVES / 'ordinary_validation_matrix.json')
    for group, cells, settings in (
        ('paired', traffic['cells'], traffic['resources']),
        ('stress', traffic['narrow_stress']['cells'], traffic['resources']),
        ('validation', validation['cells'], validation['resources']),
    ):
        for index, cell in enumerate(cells):
            road = cell['road']
            method = 'selective' if cell['method'] == 'selective_archive' else cell['method']
            scenario = ('nominal','entry_capacity','eta_error','combined')[index] if group == 'stress' else None
            for entry in cell['records']:
                yield dict(id=f'{TRAFFIC}-{group}-{index:02}-{entry["seed"]}', family=TRAFFIC,
                           seed=entry['seed'], group=group, road=road, method=method,
                           label=cell['label'], scenario=scenario, config=settings, old=entry,
                           recipe=list(recipe(method, road, scenario)))

    recovery = read(ARCHIVES / 'recovery_matrix.json')
    for cell in recovery['cells']:
        for entry in cell['records']:
            yield dict(id=f'{RECOVERY}-{cell["road"]}-{cell["method"]}-{entry["seed"]}',
                       family=RECOVERY, arm=cell['road'], method=cell['method'],
                       label=cell['label'], seed=entry['seed'], config=recovery['resources'],
                       old=entry, incidents=recovery['incidents'])

    # The study reader also contains static reference tables and historical GPS
    # observations. Here we match only locally saved, executable traffic runs.
    seen = set()
    for file in sorted(PROJECTS_HOME.glob('*/runs/*/result.json')):
        if file.is_relative_to(REPLAY_PROJECT):
            continue
        run = read(file)
        options = run['parameters']
        if options.get('preset') not in ('custom','traffic','dispatch','full') or run.get('study_source') == '既有归档回放':
            continue
        project_file = file.parents[2] / 'project.json'
        metadata = read(project_file)
        rev = int(run['mine_revision'])
        model_relative = metadata.get('mine_revisions',{}).get(str(rev),{}).get('directory','models')
        model_dir = project_file.parent / model_relative
        model = sha(model_dir/'mine.json')
        query = sha(model_dir/'query_joint_shrinkage_100.json')
        token = sha256(json.dumps([model,query,options],sort_keys=True).encode()).hexdigest()
        if token in seen:
            continue
        seen.add(token)
        yield dict(id=f'{LOCAL}-{options["preset"]}-{options["seed"]}-{token[:10]}',
                   family=LOCAL, source=str(project_file), revision=rev, mine_sha256=model,
                   query_sha256=query, options=options, old=run['kpi'])


def verify_classic(log, result):
    from vehicle_load import verify_production
    verify_production(log, result['kpi'])
    noise = PROTOCOL['joint_noise_spec']
    if result['joint_noise_spec'] != noise or any(log['scenario'].get(k) != v for k, v in noise.items()):
        raise ValueError('The replay does not match the full routine variation protocol')


def configure_payload():
    from src.simulator import TRUCK_TYPES
    from vehicle_load import PAYLOAD_T
    TRUCK_TYPES['dn145']['payload_t'] = PAYLOAD_T


def run_resource(job, folder):
    sys.path.insert(0, str(JOINT))
    import study
    study.init(job['case'])
    if study.ENGINE.table_hash != job['parent_model']:
        raise ValueError('Resource engine does not reproduce the archived model hash')
    configure_payload()
    study.W = folder
    result = study.run_job(job['design'])
    from replay_io import load
    replay = folder / result['replay_file']
    verify_classic(load(replay), result)
    cost = study.cost(result)
    result.update(unit_cost=cost/result['kpi']['total_tons'] if result['kpi']['total_tons'] else None,
                  fee_basis='V12 示例费用口径')
    return result, replay


def call_traffic(job, path):
    from importlib import import_module
    subdir, module, name, shape = job['recipe']
    sys.path.insert(0, str(ROOT / subdir))
    run = getattr(import_module(module), name)
    base = (job['seed'], path)
    trucks, shift = (job['config'][k] for k in ('truck_count','shift_min'))
    if shape == 'short':
        run(*base)
    elif shape == 'road':
        run(job['method'], *base, trucks, shift, job['road'])
    elif shape == 'method':
        run(job['method'], *base, trucks, shift)
    elif shape == 'challenge':
        run(*base, trucks, shift, job['scenario'] or 'nominal')
    else:
        run(*base, trucks, shift)


def run_traffic(job, folder):
    from gzip import open as gzip_open
    import json
    path = folder / 'replay.json.gz'
    if not path.exists():
        call_traffic(job, path)
    with gzip_open(path, 'rt', encoding='utf8') as stream:
        data = json.load(stream)
    if (data['seed'], data['trucks'], data['shift_min'], data['case']) != (
        job['seed'], job['config']['truck_count'], job['config']['shift_min'], 'mixed'
    ):
        raise ValueError('Traffic replay seed, fleet or shift differs from the manifest')
    if job['method'] in ('point_demand_mcf','selective','fixed','d3qn','narrow_aware','coal_spoil_guard'):
        sys.path.insert(0, str(ROOT / 'research_short_batch_20261119'))
        from experiment import install_hold_replay, review
        install_hold_replay()
        audit = review(path, data)
    else:
        sys.path[:0] = [str(ROOT / 'research_dispatch_cycle_20261119'), str(ROOT / 'research_immediate_mcf_20261119')]
        from study import replay
        audit = replay(path, data)
    from ordinary_mcf import diagnostics
    return dict(kpi=data['kpi'], audit=audit, diagnostics=diagnostics(data),
                road_scenario=data.get('road_scenario','narrow'), challenge=data.get('challenge'),
                independent_rechecked=True, executed_case=data.get('case_definition')), path


def run_recovery(job, folder):
    facility = ROOT / 'research_facility_incident_20261130'
    recovery = ROOT / 'research_swap_recovery_20261201'
    sys.path[:0] = [str(recovery), str(facility)]
    import campaign as incident
    incident.initialize()
    configure_payload()
    if [vars(event) for event in incident.INCIDENTS] != job['incidents']:
        raise ValueError('The facility outages do not match the archived design')
    method, seed, resources = (job[k] for k in ('method','seed','config'))
    from replay_io import load, save
    if job['arm'] == 'fault':
        if method in ('station_calendar','preventive_review'):
            import run_campaign
            from shutil import copy2
            copy2(recovery / 'design.json', folder / 'design.json')
            run_campaign.HERE = folder
            result = run_campaign.execute(method, seed, resources)
        else:
            from shutil import copy2
            copy2(facility / 'design.json', folder / 'design.json')
            incident.HERE = folder
            (folder / 'replays').mkdir(exist_ok=True)
            result = incident.execute(method, seed, resources)
        path = Path(result['replay_file'])
        log = load(path)
    else:
        import frozen_engine
        import tuned_dispatch
        from revision14_dispatch import ProductionContinuityMCF
        from src.independent_audit import audit_serialized_log
        chosen, forward = incident.selection_data()
        frozen_engine.EnhancedD3QN = (tuned_dispatch.policy(chosen['method'])
                                     if method == 'ss_ambc' else ProductionContinuityMCF)
        result = incident.ENGINE.run('ss_d3qn_b', seed=seed, include_log=True, **resources,
                                     config_override=chosen['config'] if method == 'ss_ambc' else forward)
        log = result.pop('replay_log')
        audit = audit_serialized_log(log, incident.ENGINE.network, transport_reserve_soc_pct=21.5808,
                                     swap_arrival_soc_pct=19.)
        if audit != result['audit']:
            raise ValueError('Independent no-outage replay returned a different audit')
        path = folder / 'replay.json.gz'
        save(path, log)
    verify_classic(log, result)
    return result, path


def run_local(job, folder):
    from core import Project
    from traffic_runtime import run

    original = Project(job['source'],recover=False)
    model = original.model_dir(job['revision'])
    if (sha(model/'mine.json'),sha(model/'query_joint_shrinkage_100.json')) != (
            job['mine_sha256'],job['query_sha256']):
        raise ValueError('The local traffic map has changed since the plan was recorded')
    root = REPLAY_PROJECT / '交通算例快照' / job['id']
    if not (root/'project.json').is_file():
        root.mkdir(parents=True,exist_ok=True)
        copytree(original.root/'models',root/'models',dirs_exist_ok=True)
        meta = dict(original.meta, current_revision=job['revision'], last_result=None, name=root.name)
        write(root/'project.json',meta)
    project = Project(root/'project.json',recover=False)
    result_file = project.root/'runs'/job['id']/'result.json'
    if not result_file.is_file():
        result_file = run(project,job['revision'],job['id'],job['options'],
                          lambda message,**kw: print(message,kw,flush=True))
    result = read(result_file)
    from shutil import copy2
    source = project.path(result['replay_file'])
    if sha(source) != result['replay_sha256']:
        raise ValueError('The local traffic replay has a mismatched hash')
    dest = folder/'replay.json.gz'
    copy2(source,dest)
    return result,dest


def run_one(manifest, identity):
    jobs = {job['id']: job for job in read(manifest)['jobs']}
    job = jobs[identity]
    folder = manifest.parent / 'runs' / identity
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / 'result.json'
    if dest.exists():
        old = read(dest)
        if old['run_spec'] != job or sha(folder / old['rerun_replay']) != old['rerun_replay_sha256']:
            raise ValueError(f'Rerun output does not match its design: {identity}')
        return
    runner = {V12:run_resource, TRAFFIC:run_traffic, RECOVERY:run_recovery, LOCAL:run_local}[job['family']]
    start = monotonic()
    result, path = runner(job, folder)
    result.update(run_spec=job, rerun_replay=path.relative_to(folder).as_posix(),
                  rerun_replay_sha256=sha(path), elapsed_rerun_seconds=monotonic()-start, rerun_at=stamp())
    write(dest,result)


def batch(out, workers, families, limit):
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / 'manifest.json'
    design = dict(schema='workbench-rerun.v1', method_code_sha256=sha(Path(__file__)),
                  vehicle_payload=dict(resource_t=87, recovery_t=87, traffic='煤 49.5 t／剥离 87 t'),
                  archive_digests={p.name:sha(p) for p in ARCHIVES.glob('*matrix.json')},
                  jobs=list(plan()))
    if manifest.exists() and read(manifest) != design:
        raise ValueError('Output directory already has a different manifest')
    write(manifest, design)
    jobs = [j for j in design['jobs'] if not families or j['family'] in families]
    # Interleave the queue so each comparison group makes progress.
    groups = {}
    for job in jobs:
        groups.setdefault(job['family'],[]).append(job)
    from itertools import zip_longest
    jobs = [job for round_jobs in zip_longest(*groups.values()) for job in round_jobs if job is not None]
    if limit is not None:
        jobs = jobs[:limit]
    logs = out / 'logs'
    logs.mkdir(exist_ok=True)

    def run(job):
        with (logs / f'{job["id"]}.log').open('ab') as log:
            return subprocess.run(
                [sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),'--one',
                 str(manifest),job['id']], stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW).returncode

    totals = Counter(j['family'] for j in jobs)
    done = Counter()
    failures = []

    def snapshot():
        status = dict(updated=stamp(), planned=dict(totals), completed=dict(done), failed=failures)
        write(out / ('progress-'+'-'.join(families)+'.json' if families else 'progress.json'), status)
        print(status, flush=True)

    snapshot()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run,j):j for j in jobs}
        for future in as_completed(futures):
            job = futures[future]
            if future.result() == 0:
                done[job['family']] += 1
            else:
                failures.append(job['id'])
            snapshot()
    return 1 if failures else 0


def main():
    for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS'):
        os.environ[key] = '1'
    cli = argparse.ArgumentParser()
    cli.add_argument('--out',type=Path,default=OUT)
    cli.add_argument('--workers',type=int,default=6)
    cli.add_argument('--family',choices=(V12,TRAFFIC,RECOVERY,LOCAL),action='append',default=[])
    cli.add_argument('--limit',type=int)
    cli.add_argument('--one',nargs=2)
    args = cli.parse_args()
    if args.one:
        run_one(Path(args.one[0]),args.one[1])
        return 0
    return batch(args.out,args.workers,args.family,args.limit)


if __name__ == '__main__':
    sys.exit(main())
