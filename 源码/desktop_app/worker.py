"""Isolated computation worker. No imports from the live research workspace."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import sys
import time
import traceback

from core import ASSETS, Project, data_root, read, write, sha, stamp, validate_scenario, process_identity


def setup(case,project=None,revision=0,scenario=None):
    root=ASSETS/'research';parent=root/'mine_operations_v12_joint_20261021'
    folders=['mine_operations_v27_memo_refine_20261023','mine_operations_v21_production_20261022',
             'mine_operations_v20_consistent_20261021','mine_operations_v19_intent_20261021',
             'mine_operations_v18_fair_chain_20261021','mine_operations_v17_mixed_chain_20261021',
             'mine_operations_v16_six_20261021']
    sys.path[:0]=[str(root/f) for f in folders]+[str(parent/case),str(parent)]
    for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[k]='1'
    # Validate snapshot before executing external Python sources.
    manifest=read(ASSETS/'manifest.json')
    for record in manifest['files']:
        if sha(ASSETS/record['relative'])!=record['snapshot_sha256']:
            raise ValueError('计算快照校验失败：'+record['relative'])
    from joint_engine import OperatingEngine
    if project is not None and (revision or (scenario and ('active_shovel_ids' in scenario or 'active_station_ids' in scenario))):
        from model_runtime import install
        counts=install(project,revision)
        if scenario:counts(scenario)
    engine=OperatingEngine()
    if project is not None and (revision or (scenario and ('active_shovel_ids' in scenario or 'active_station_ids' in scenario))):
        engine.table_hash=hashlib.sha256(json.dumps({'parent':engine.table_hash,'revision':revision,
            'model':sha(project.model_dir(revision)/'mine.json'),'query':sha(project.model_dir(revision)/'query_joint_shrinkage_100.json'),
            'adapter':read(ASSETS/'native_code_manifest.json')['model_runtime.py'] if getattr(sys,'frozen',False) else sha(Path(__file__).parent/'model_runtime.py')},sort_keys=True).encode()).hexdigest()
    return engine


def main(job_file):
    path=Path(job_file);job=read(path);project=Project(job['project'],recover=False);start=time.monotonic()
    job.update(worker_pid=os.getpid(),process_identity=process_identity(os.getpid()))
    def status(message,**kwargs):
        job.update(state='running',message=message,updated=stamp(),**kwargs);write(path,job)
        print(json.dumps({'message':message,**kwargs},ensure_ascii=True),flush=True)
    try:
        case=project.meta['case'];payload=job['payload']
        revision=int(payload.get('mine_revision',0))
        if job['kind']=='audit':revision=int(read(project.root/payload['result_file']).get('mine_revision',0))
        status('校验冻结模型与参数',progress=2)
        if job['kind']=='data_import':
            from data_intake import import_tasks
            source=Path(payload['file'])
            if source.stat().st_size>50*1024**2:raise ValueError('本版单个任务CSV上限50 MB，请按日期分文件导入')
            status('检查任务字段、时间、距离与SOC',progress=25)
            result=import_tasks(project,source)
            job.update(state='succeeded',message='历史任务导入完成',progress=100,output=f'datasets/{result["id"]}/quality_report.json',updated=stamp())
            write(path,job);return 0
        if job['kind'] in {'map_check','map_publish'}:
            from mine_editor import draft_model,publish
            if project.current_revision!=revision:raise ValueError('矿场版本已切换，请重新载入草稿')
            source=payload['source'];status('检查道路连接、设施接入与参数迁移',progress=30)
            if job['kind']=='map_publish':
                new_revision,report=publish(project,source,payload['note']);output={'revision':new_revision,'report':report}
            else:
                _,_,report,_=draft_model(project,source);output=report
            dest=project.root/'drafts'/f'{job["id"]}_check.json';write(dest,output)
            job.update(state='succeeded',message='检查完成' if job['kind']=='map_check' else '新版本已发布',progress=100,output=dest.relative_to(project.root).as_posix(),updated=stamp())
            write(path,job);return 0
        if job['kind'] in {'traffic_run', 'traffic_audit', 'traffic_tyre'}:
            from traffic_runtime import audit_file, run, tyre_wear, zip_read
            kind = job['kind']
            if kind == 'traffic_run':
                dest = run(project, revision, job['id'], payload['research'], status)
            else:
                saved = read(project.path(payload['result_file']))
                replay = project.path(saved['replay_file'])
                if sha(replay) != saved['replay_sha256']:
                    raise ValueError('研究回放文件校验失败')
                if kind == 'traffic_audit':
                    status('按研究模型复核原始交通日志', progress=40)
                    audit = audit_file(replay, saved['parameters']['preset'],
                                       model_dir=project.model_dir(saved.get('mine_revision',0)),
                                       incidents=saved['parameters'].get('incidents'))
                    dest = replay.parent/'recheck.json'
                    write(dest, {'audit': audit, 'matches_saved': audit == saved['audit']})
                else:
                    status('按已保存轨迹计算分轴磨耗', progress=40)
                    pricing = payload['pricing']
                    cost = tyre_wear(zip_read(replay), pricing)
                    dest = project.root/'tyre_evaluations'/f'{job["id"]}.json'
                    write(dest, {'source_run': saved['run_id'], 'research_replay_sha256': saved['replay_sha256'],
                                 'pricing': pricing, 'cost': cost, 'created': stamp()})
            job.update(state='succeeded', message='完成', output=dest.relative_to(project.root).as_posix(),
                       progress=100, updated=stamp())
            write(path, job)
            return 0
        engine=setup(case,project,revision,payload.get('scenario'))
        if revision==0:
            for name in ['mine.json','query_joint_shrinkage_100.json']:
                if sha(project.model_dir(0)/name)!=sha(data_root(case)/'model'/name):raise ValueError('原始模型与冻结快照不一致')
        if job['kind']=='route':
            status('计算路线',progress=30)
            route=engine.network.shortest_route(payload['from_id'],payload['to_id'],'dn145',payload['payload_state'])
            result={'from_id':route.from_id,'to_id':route.to_id,'distance_km':route.distance_m/1000,
                'travel_time_min':route.travel_time_min,'soc_delta_pct':route.soc_delta_pct,
                'equivalent_energy_kwh_assumed':route.soc_delta_pct*8,'capacity_kwh':800,
                'points':route.points,'segment_ids':route.segment_ids,'source_distance_m':route.source_distance_m,'mine_revision':revision}
            dest=project.root/'cache'/f'{job["id"]}.json';write(dest,result)
        elif job['kind']=='run':
            scenario=validate_scenario(payload['scenario']);chosen=read(ASSETS/f'{case}_policy.json')['candidate']
            from operations import computation_signature, preflight
            check=preflight(project,scenario)
            if not check['passed']:raise ValueError('\n'.join(i['message'] for i in check['issues'] if i['level']=='error'))
            signature=computation_signature(project,scenario,revision)
            import frozen_engine
            import tuned_dispatch
            from replay_io import save,load
            from src.independent_audit import audit_serialized_log
            from joint_fields import SPEC
            cls=tuned_dispatch.policy(chosen['method'])
            # UI progress instrumentation: call the original method unchanged, then observe its public clock.
            original=cls.can_include_batch_candidate
            last=[-1.]
            def observe(self,*args,**kwargs):
                value=original(self,*args,**kwargs)
                now=float(getattr(self,'current_time',0))
                if now-last[0]>=max(1.,scenario['shift_min']/100):
                    last[0]=now;status(f'仿真时刻 {now:.1f} / {scenario["shift_min"]:g} min',progress=min(88,5+80*now/scenario['shift_min']),sim_time=now)
                return value
            cls.can_include_batch_candidate=observe
            frozen_engine.EnhancedD3QN=cls
            status('运行最终SS-AMBC，保留常态联合波动',progress=5)
            if revision or 'active_shovel_ids' in scenario or 'active_station_ids' in scenario:
                from model_runtime import run_published
                result=run_published(engine,scenario,config_override=chosen['config'],include_log=True)
            else:
                result=engine.run('ss_d3qn_b',seed=int(scenario['seed']),truck_count=int(scenario['truck_count']),
                    shovel_count=int(scenario['shovel_count']),station_count=int(scenario['station_count']),
                    battery_packs_per_station=int(scenario['battery_packs_per_station']),shift_min=scenario['shift_min'],
                    config_override=chosen['config'],include_log=True)
            log=result.pop('replay_log')
            active_ids=log['scenario'].get('published_active_shovel_ids')
            if active_ids:
                kinds={engine.network.facilities[k]['type'] for k in active_ids}
                result['material_scope']='mixed' if len(kinds)>1 else 'coal' if 'coal_shovel' in kinds else 'spoil'
                log['scenario']['material_scope']=result['material_scope']
            assert result['joint_noise_spec']==SPEC and all(log['scenario'].get(k)==v for k,v in SPEC.items())
            assert log['scenario']['ideal_execution_guard'] is False
            status('保存完整执行回放',progress=90)
            folder=project.root/'runs'/job['id'];folder.mkdir(parents=True,exist_ok=True)
            replay=folder/'replay.json.gz';save(replay,log)
            status('独立核查SOC、预约、库存及返场',progress=95)
            audit=audit_serialized_log(load(replay),engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert audit==result['audit'],'独立回放结果不一致'
            result.update(run_id=job['id'],case=case,created=stamp(),display_method='SS-AMBC',bundle_id=project.meta['bundle_id'],mine_revision=revision,
                          computation_signature=signature,operating_scenario=scenario,
                          mine_model_sha256=sha(project.model_dir(revision)/'mine.json'),
                          selected_candidate=chosen['id'],method_parameters=chosen['method'],policy_config=chosen['config'],
                          replay_file=replay.relative_to(project.root).as_posix(),replay_sha256=sha(replay),
                          run_scope='desktop user scenario; not a new formal comparison',independent_rechecked=True)
            result['parameters']['policy']='SS-AMBC'
            result['kpi']['shift_minutes']=scenario['shift_min']
            result['result_identity']=hashlib.sha256(json.dumps({'parameters':result['parameters'],'kpi':result['kpi'],
                'audit':audit,'bundle':project.meta['bundle_id'],'mine_revision':revision,'mine_model_sha256':result['mine_model_sha256'],
                'model_sha256':result['model_sha256']},sort_keys=True).encode()).hexdigest()
            dest=folder/'result.json';write(dest,result)
            project.meta['last_result']=dest.relative_to(project.root).as_posix();project.save()
        elif job['kind']=='audit':
            from replay_io import load
            from src.independent_audit import audit_serialized_log
            row=read(project.root/payload['result_file']);replay=project.root/row['replay_file']
            if sha(replay)!=row['replay_sha256']:raise ValueError('回放文件摘要已改变')
            status('重新独立审计回放',progress=45)
            audit=audit_serialized_log(load(replay),engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            dest=project.root/'runs'/row['run_id']/'recheck.json'
            write(dest,{'audit':audit,'matches_saved':audit==row['audit'],'created':stamp(),'replay_sha256':sha(replay)})
        else:raise ValueError('不支持的任务类型')
        job.update(state='succeeded',message='完成',progress=100,output=dest.relative_to(project.root).as_posix(),elapsed_seconds=time.monotonic()-start,updated=stamp())
        write(path,job);print(json.dumps({'state':'succeeded','output':job['output']},ensure_ascii=False),flush=True)
    except Exception as exc:
        job.update(state='failed',message=str(exc),traceback=traceback.format_exc(),updated=stamp())
        write(path,job);print(traceback.format_exc(),flush=True);return 1
    return 0
