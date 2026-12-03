"""Capture and verify the native V5 interface using an already-recorded run."""
import json
import traceback

from PySide6.QtTest import QTest

from core import write
from traffic_runtime import VERSION


def verify_traffic(window, app, report):
    report.parent.mkdir(parents=True, exist_ok=True)
    outcome = {}
    window.error = lambda error: window.log.appendPlainText(str(error))

    def capture(name):
        QTest.qWait(900)
        if not window.grab().save(str(report.parent/f'{name}.png')):
            raise RuntimeError(f'Could not capture {name}')

    def wait_worker():
        for _ in range(600):
            if window.process is None:
                job = json.loads(window.job_path.read_text(encoding='utf8'))
                assert job['state']=='succeeded', job
                return job
            QTest.qWait(100)
        raise RuntimeError('Worker did not complete')

    try:
        assert window.result['engine']==VERSION and window.result['study_source']=='既有归档回放'
        archived_hash = window.result['replay_sha256']
        window.tabs.setCurrentIndex(1)
        window.preset.setCurrentIndex(window.preset.findData('full'))
        capture('01_V5方案配置')
        assert {'ss_ambc','traffic','dispatch','full'}<=set(window.preset.itemData(i) for i in range(window.preset.count()))
        window.audit_result();wait_worker()
        assert '重新独立审计：通过；与保存结果一致' in window.audit_summary.text()
        window.tabs.setCurrentIndex(2)
        window.price_tyres();wait_worker()
        assert window.tyre_valuation['cost']['total']>0
        assert window.tyre_valuation['research_replay_sha256']==archived_hash
        window.costs['energy_price_per_kwh'].setText('0.8')
        window.reprice()
        target=window.export_to(report.parent/'示例导出')
        assert all(target.with_suffix(s).is_file() for s in ('.html','.pdf','.csv','.json'))
        capture('02_分轴轮胎磨耗与费用')
        window.tabs.setCurrentIndex(3)
        window.replay_views.setCurrentIndex(0)
        window.slider.setValue(7500)
        replay=window.traffic_replay
        vehicles, blocks, stations = replay.snapshot(45000)
        congested=max(blocks,key=lambda k:blocks[k]['queue_ab']+blocks[k]['queue_ba'])
        queue=blocks[congested]
        assert queue['queue_ab']+queue['queue_ba']>0
        assert '当前无排队' not in window.traffic_summary.text()
        view=window.replay_3d
        assert not view.qml_errors, view.qml_errors
        marker=next(row for row in view.scene.trafficMarkers if row['id']==congested)
        obj=view.quick.rootObject()
        obj.setProperty('cameraMode','overview')
        for name,value in [('panX',marker['x']),('panY',marker['y']),('panZ',marker['z']),('distance',95),('pitch',-55)]:
            obj.setProperty(name,value)
        capture('03_三维窄路双向等待')
        no_pack=next(fid for fid,row in stations.items() if row['full']==0)
        view.scene.selectFacility(no_pack);view.camera('facility')
        assert view.scene.selectedFacility['full']==0 and view.scene.selectedFacility['next_ready_min']>0
        capture('04_三维换电库存')
        window.slider.setValue(window.slider.maximum())
        view.camera('overview')
        finished=replay.snapshot(replay.shift*60)[0]
        assert sum(v['returned'] for v in finished)==100
        moving = max(0,min(window.slider.maximum(),round((min(v['return_time'] for v in replay.vehicles.values())-60)/6)))
        window.slider.setValue(moving)
        assert any(v['state']=='returning' for v in replay.snapshot(moving*6)[0])
        window.slider.setValue(window.slider.maximum())
        view.scene.selectVehicle(finished[0]['id'])
        capture('05_三维班末返场状态')
        legacy=next(i for i,r in enumerate(window.rows) if r.get('engine')!=VERSION)
        window.run_select.setCurrentIndex(legacy)
        assert not window.traffic_summary.isVisible() and window.vehicle_table.rowCount()>0
        outcome=dict(passed=True, archive_sha256=archived_hash, returned=100,
                     narrow_queue={k:v for k,v in queue.items() if k!='point'},
                     empty_station=no_pack, legacy_replay=True)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    finally:
        write(report,outcome)
        app.exit(0 if outcome['passed'] else 1)
