"""Two actual SS-AMBC business runs through the GUI queue, in an isolated project."""
from copy import deepcopy
from pathlib import Path
import sys,time,traceback
from PySide6.QtCore import QTimer
from core import read,write,sha
from operations import build_candidates,new_campaign,compare_campaign,export_comparison,computation_signature,COST_KEYS


def verify_product_runtime(w,app,target):
    target.parent.mkdir(parents=True,exist_ok=True);started=time.monotonic();state={'phase':'start'}
    def fail():
        write(target,dict(passed=False,phase=state,error=traceback.format_exc()))
        if w.process:w.cancel_job();w.process.waitForFinished(3000)
        w.close();app.exit(2)
    try:
        if w.project is None:raise ValueError('计算验收需要隔离项目')
        s=deepcopy(w.project.meta['scenario']);s.update(truck_count=100,shift_min=180,seed=20916001)
        # Exercise explicit facility injection, with a different deterministic order.
        mine=w.mine
        s['active_shovel_ids']=[f['id'] for f in mine['facilities'] if 'shovel' in f['type']][:s['shovel_count']][::-1]
        s['active_station_ids']=[f['id'] for f in mine['facilities'] if f['type']=='swap_station'][:s['station_count']][::-1]
        costs={key:1.0 for key in COST_KEYS};costs['swap_fee_includes_energy']=True
        matrix='--runtime-matrix' in sys.argv
        candidates=[s,dict(s,truck_count=120)] if matrix else [s]
        seeds=[20916001] if matrix else [20916001,20916002]
        c=new_campaign(w.project,candidates,seeds,costs,{})
        p=w.product;p.campaign=c;p.running=True;w.tabs.setCurrentIndex(6);p.persist();p.next_run()
        state['phase']='first_campaign'
        timer=QTimer(w);timer.setInterval(750);w.runtime_acceptance_timer=timer
        def poll():
            try:
                if time.monotonic()-started>600:raise TimeoutError('单次工程验收超过10分钟，保留现场，不重新运行')
                if state['phase']=='first_campaign' and matrix and not state.get('cancellation_checked') and w.process:
                    job=read(w.job_path)
                    if job.get('progress',0)>=10:
                        state['phase']='pause_check';p.stop_campaign();return
                if state['phase']=='pause_check' and not w.process:
                    assert any(r['state']=='interrupted' for r in c['rows'])
                    state.update(cancellation_checked=True,phase='first_campaign');p.resume_campaign();return
                if w.process or p.running:return
                if state['phase']=='first_campaign':
                    out=compare_campaign(w.project,c)
                    assert len(out['summaries'])==len(candidates)
                    assert all(row['state']=='succeeded' for row in c['rows']),c
                    results=[read(w.project.root/'runs'/row['run_id']/'result.json') for row in c['rows']]
                    assert all(r['audit']['passed'] for r in results),[(r['audit']) for r in results]
                    assert all(r['joint_noise_spec']['joint_noise_version']=='joint-routine.v1' for r in results)
                    assert all(r['operating_scenario']['active_shovel_ids']==s['active_shovel_ids'] for r in results)
                    assert all(r['computation_signature']==computation_signature(w.project,r['operating_scenario']) for r in results)
                    state.update(first_run_ids=[r['run_id'] for r in results],first_comparison=out)
                    w.grab().save(str(target.parent/'planning_completed.png'))
                    export_comparison(w.project,c,target.parent/'exports')
                    # Same inputs must reuse, not launch a third/fourth simulation.
                    reused=new_campaign(w.project,candidates,seeds,costs,{})
                    p.campaign=reused;p.running=True;p.persist();state['reused_campaign_id']=reused['id'];state['phase']='cache_campaign';p.next_run()
                elif state['phase']=='cache_campaign':
                    assert all(r.get('reused') for r in p.campaign['rows'])
                    assert [r['run_id'] for r in p.campaign['rows']]==state['first_run_ids']
                    # Fee changes never cause new simulation.
                    before=len(w.project.results());p.campaign['costs']['vehicle_fee_per_hour']=2;p.persist()
                    assert len(w.project.results())==before
                    w.tabs.setCurrentIndex(2);w.refresh_results();w.export_to(target.parent/'exports');app.processEvents();w.grab().save(str(target.parent/'result_completed.png'))
                    w.tabs.setCurrentIndex(3);w.slider.setValue(900);app.processEvents();w.grab().save(str(target.parent/'replay_completed.png'))
                    timer.stop();write(target,dict(passed=True,version='4.0.0',packaged=bool(getattr(sys,'frozen',False)),
                        new_business_runs=2,no_formal_baseline_reruns=True,full_joint_noise=True,explicit_facility_injection=True,
                        same_inputs_reused=True,reprice_without_simulation=True,audit_passed=True,resource_configurations=len(candidates),
                        stop_and_resume_verified=bool(state.get('cancellation_checked')),elapsed_seconds=time.monotonic()-started,state=state))
                    w.close();app.quit()
            except Exception:timer.stop();fail()
        timer.timeout.connect(poll);timer.start()
    except Exception:fail()
