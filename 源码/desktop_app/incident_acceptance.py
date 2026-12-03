"""A small Windows integration check for incident settings, execution and replay."""
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest

from core import read, sha, write
from traffic_runtime import zip_read


def verify_incidents(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    errors=[]
    window.error=lambda error:errors.append(str(error))

    def capture(widget,name):
        QTest.qWait(500)
        assert widget.grab().save(str(report.parent/(name+'.png')))

    def wait_job():
        for _ in range(1200):
            if window.process is None:
                job=read(window.job_path)
                assert job['state']=='succeeded',job
                return job
            QTest.qWait(100)
        raise RuntimeError('故障情景功能检查超时')

    try:
        p=window.project
        config={'road_full':('S00046@63',24,0,12), 'road_partial':('S00083@94',47,0,12),
                'crusher_out':('FAC_021',28,0,22), 'swap_out':('FAC_024',54,4,25)}
        window.resize(1460,950)
        window.tabs.setCurrentIndex(1)
        window.preset.setCurrentIndex(window.preset.findData('custom'))
        for k,v in {'truck_count':16,'shift_min':240,'seed':721}.items():
            window.traffic_controls[k].setValue(v)
        done=[]

        def edit():
            dialog=app.activeModalWidget()
            try:
                for kind,(road,start,span,repair) in config.items():
                    enabled,targets,controls=dialog.entries[kind]
                    enabled.setChecked(True)
                    targets.setCurrentIndex(targets.findData(road))
                    assert targets.currentData()==road
                    for k,v in dict(start_min=start,window_min=span,repair_min=repair,chance_pct=100).items():
                        controls[k].setValue(v)
                capture(dialog,'01_故障情景配置')
                done.append(True)
                dialog.apply()
            except Exception:
                errors.append(traceback.format_exc())
                dialog.reject()

        QTimer.singleShot(170,edit)
        window.incident_button.click()
        assert done and not errors,errors
        assert len(window.incident_plan)==4
        window.run_traffic()
        job=wait_job()
        result=read(p.path(job['output']))
        data=zip_read(p.path(result['replay_file']))
        assert result['audit']['passed'],result['audit']
        incidents={z['kind']:z for z in data['incident_events']}
        assert set(incidents)==config.keys(),incidents
        assert data['kpi']['returned']==16 and data['kpi']['total_tons']>0
        window.audit_result()
        audit=read(p.path(wait_job()['output']))
        assert audit['matches_saved'] and audit['audit']['passed']
        assert sha(p.path(result['replay_file']))==result['replay_sha256']
        window.tabs.setCurrentIndex(3)
        window.replay_views.setCurrentIndex(1)
        event=incidents['road_full']
        sample=max(event['start_s']+30,incidents['crusher_out']['start_s']+10)
        window.seek_replay_time(sample)
        assert {'road_full','crusher_out'}<={k[0] for k in window.replay_map.incident_items}
        window.replay_map.locate_truck(event['vehicle'])
        window.replay_map.scale(2.2,2.2)
        capture(window,'02_二维封路与受料点停运')
        window.replay_views.setCurrentIndex(0)
        view=window.replay_3d
        view.scene.selectVehicle(event['vehicle'])
        obj=view.quick.rootObject()
        obj.setProperty('cameraMode','follow')
        for k,v in [('yaw',-36),('pitch',-50),('distance',130)]:
            obj.setProperty(k,v)
        assert any(z.get('incident') and z['id']==event['target'] for z in view.scene.trafficMarkers)
        assert window.replay_vehicle_rows[event['vehicle']]['trafficKind']=='breakdown'
        assert not view.qml_errors,view.qml_errors
        capture(window,'03_三维故障矿卡与道路限行')
        window.seek_replay_time(incidents['swap_out']['start_s']+90)
        view.locate_device('facility','FAC_024')
        obj.setProperty('inspectEquipment',False)
        assert any(z.get('incident') and z['id']=='FAC_024' for z in view.scene.trafficMarkers)
        capture(window,'04_换电站停运与维修')
        window.seek_replay_time(max(z['end_s'] for z in incidents.values())+10)
        assert not window.replay_map.incident_items
        assert not any(z.get('incident') for z in view.scene.trafficMarkers)
        outcome=dict(passed=True,project=str(p.file),kpi={k:data['kpi'][k] for k in
                     ('total_tons','completed_trips','returned','incident_realized','swaps')},
                     incidents=list(incidents.values()),audit=audit)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc(),software_errors=errors)
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
