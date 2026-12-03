"""Exercise V5.1's native editor, worker and replay against the example project."""
import math
import traceback

from PySide6.QtTest import QTest

from core import read, sha, write
from traffic_runtime import scenario_revision, zip_read


def verify_roads(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    outcome={}
    window.error=lambda error:window.log.appendPlainText(str(error))

    def capture(name):
        QTest.qWait(750)
        if not window.grab().save(str(report.parent/f'{name}.png')):
            raise RuntimeError('截图保存失败：'+name)

    def wait_worker():
        for _ in range(600):
            if window.process is None:
                job=read(window.job_path)
                assert job['state']=='succeeded',job
                return
            QTest.qWait(100)
        raise RuntimeError('计算任务超时')

    def find_vehicle(vid,time_s):
        window.slider.setValue(round(time_s/6))
        view=window.replay_3d
        view.scene.selectVehicle(vid)
        obj=view.quick.rootObject()
        status=next(row for row in view.scene.vehicleSnapshot if row['id']==vid)
        obj.setProperty('cameraMode','follow')
        for key,value in [('yaw',-38),('pitch',-52),('distance',52)]:
            obj.setProperty(key,value)
        return status

    try:
        p=window.project
        base_revision=p.current_revision
        old=next(r for r in window.rows if r['run_id']=='archive_full_20883001')
        old_replay=p.path(old['replay_file'])
        old_digest=sha(old_replay)
        query_digest=sha(p.model_dir()/'query_joint_shrinkage_100.json')
        window.tabs.setCurrentIndex(4)
        editor=window.editor;editor.forms.setCurrentIndex(1)
        editor.roads.setCurrentIndex(editor.roads.findData('S00077@102'))
        assert editor.traffic_mode.currentData()=='passing'
        assert editor.traffic_start.value()==20 and editor.traffic_end.value()==80
        if editor.traffic_width.text()!='18.5':
            editor.traffic_width.setText('18.5')
            editor.apply_traffic_attributes()
            editor.note.setText('V5.1 Windows 功能验收：会车区有效宽度微调')
            editor.publish();wait_worker()
            p=window.project
            assert p.current_revision==base_revision+1
        else:
            editor.show_report(read(p.model_dir()/'check_report.json'))
        assert sha(p.model_dir()/'query_joint_shrinkage_100.json')==query_digest
        assert scenario_revision(p,'traffic')==2
        editor.roads.setCurrentIndex(editor.roads.findData('S00077@102'))
        capture('01_道路有效宽度与会车限速')
        window.tabs.setCurrentIndex(1)
        window.preset.setCurrentIndex(window.preset.findData('custom'))
        for k,v in {'truck_count':8,'shift_min':240,'seed':71}.items():
            window.traffic_controls[k].setValue(v)
        capture('02_自定义道路交通方案')
        existing=next((i for i,r in enumerate(window.rows) if r['mine_revision']==p.current_revision
                       and r['parameters'].get('preset')=='custom' and r['parameters']['seed']==71),None)
        if existing is None:
            window.run_traffic();wait_worker()
        else:
            window.run_select.setCurrentIndex(existing)
        r=window.result
        assert r['parameters']['preset']=='custom' and r['mine_revision']==p.current_revision
        assert r['audit']['passed'],r['audit']
        window.audit_result();wait_worker()
        assert '与保存结果一致' in window.audit_summary.text()
        d=zip_read(p.path(r['replay_file']))
        assert set(d['manifest']['blocks'].values())=={'S00110@99:controlled'}
        movers=sorted((z for z in d['road_events'] if z.get('passing_slowdown_s',0)>1),
                      key=lambda z:z['passing_slowdown_s'],reverse=True)
        assert movers
        view=window.replay_3d
        for move in movers:
            state=find_vehicle(move['physical_vehicle'],(move['entry_s']+move['free_exit_s'])/2)
            if state['trafficKind']=='passing':
                break
        assert state['trafficKind']=='passing' and 0<state['speed_kmh']<=10+1e-6
        assert not view.qml_errors,view.qml_errors
        capture('03_三维会车限速行驶')
        window.run_select.setCurrentIndex(next(i for i,x in enumerate(window.rows) if x['run_id']==old['run_id']))
        assert sha(old_replay)==old_digest
        replay=window.traffic_replay
        s=next(z for z in replay.snapshot(45000)[0] if z['trafficKind']=='single_wait')
        assert find_vehicle(s['id'],45000)['trafficKind']=='single_wait'
        capture('04_三维单车道放行等待_原压力归档')
        verified={}
        for key,label in [('junction_wait','05_三维路口等待'),('downstream_wait','06_三维下游堵塞')]:
            found=False
            for timeline in replay.roads.values():
                for road in timeline.rows:
                    low,high=road['node_ready_s'],road['reserved_s']
                    if high-low<6:continue
                    samples=(math.ceil(low/6)*6,math.floor((high-1e-6)/6)*6)
                    for t in samples:
                        if not low<=t<high or t/6>window.slider.maximum():continue
                        if replay.waiting_state(road,timeline.at(t),t)[0]!=key:continue
                        vehicle=find_vehicle(road['physical_vehicle'],t)
                        if vehicle['trafficKind']==key:
                            capture(label)
                            verified[key]={'vehicle':vehicle['id'],'minute':t/60}
                            found=True;break
                    if found:break
                if found:break
            assert found,key
        outcome=dict(passed=True, archived_sha256=old_digest, published_revision=p.current_revision,
                     frozen_pressure_revision=2, passing_slowdown_truck_min=r['kpi']['passing_slowdown_truck_min'],
                     custom_returned=r['kpi']['returned'], passing_speed_kmh=state['speed_kmh'],
                     distinctly_verified_waits=verified, violations=r['audit']['violation_count'])
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    finally:
        write(report,outcome)
        app.exit(0 if outcome['passed'] else 1)
