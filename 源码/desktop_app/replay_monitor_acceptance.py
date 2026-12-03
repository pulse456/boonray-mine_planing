"""Read-only packaged desktop checks using existing research and SS-AMBC records."""
from pathlib import Path
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import sha, write


def verify_replay_monitor(window, app, report):
    report=Path(report);report.parent.mkdir(parents=True,exist_ok=True)
    project=window.project
    tracked=[path for row in window.rows for path in (
        project.path(row['replay_file']),project.root/'runs'/row['run_id']/'result.json')]
    snapshots={str(path):sha(path) for path in tracked}

    def save(name):
        QTest.qWait(800)
        assert window.grab().save(str(report.parent/name)),name

    def choose_run(predicate):
        row=next(i for i,r in enumerate(window.rows) if predicate(r))
        window.run_select.setCurrentIndex(row)
        window.tabs.setCurrentIndex(3)
        QTest.qWait(350)

    def click_cell(widget,index):
        widget.scrollTo(index)
        QTest.qWait(150)
        QTest.mouseClick(widget.viewport(),Qt.MouseButton.LeftButton,pos=widget.visualRect(index).center())
        QTest.qWait(250)

    try:
        choose_run(lambda r:r['run_id']=='archive_full_20883001')
        assert window.vehicle_table.rowCount()==window.replay_total==100
        assert window.wait_model.rowCount()>100
        window.slider.setValue(7500)
        QTest.qWait(400)
        broad=window.replay_3d.vehicles_in_frame()
        assert 0<broad<=100
        root=window.replay_3d.quick.rootObject()
        assert not window.replay_3d.qml_errors
        root.setProperty('panX',50000.)
        QTest.qWait(240)
        assert window.replay_3d.vehicles_in_frame()==0 and '画面内 0' in window.fleet_summary.text()
        window.fit_replay()
        window.replay_lists.setCurrentWidget(window.vehicle_table)
        vehicle=window.vehicle_table.item(0,0).text()
        click_cell(window.vehicle_table,window.vehicle_table.model().index(0,0))
        assert window.replay_3d.scene.selectedId==vehicle and root.property('cameraMode')=='follow'
        assert 1<=window.replay_3d.vehicles_in_frame()<100
        save('01_车队总览与车辆定位.png')

        window.replay_lists.setCurrentIndex(1)
        window.wait_filter.setText('单车道放行等待')
        count=window.wait_model.rowCount()
        assert count>0
        event=next(e for e in window.wait_model.rows if e.end-e.start>30)
        index=window.wait_model.index(window.wait_model.rows.index(event),0)
        click_cell(window.wait_table,index)
        assert event.start<=window.replay_time_s<event.end
        assert window.replay_3d.scene.selectedId==event.vehicle
        assert '单车道放行等待' in window.replay_3d.scene._index[event.vehicle]['stateLabel']
        save('02_等待事件定位.png')

        window.replay_views.setCurrentIndex(1)
        click_cell(window.wait_table,index)
        point=window.replay_map.mapFromScene(window.replay_map.vehicles[event.vehicle].scenePos())
        center=window.replay_map.viewport().rect().center()
        assert (point-center).manhattanLength()<=4
        assert window.replay_map.vehicles_in_frame()>0
        window.replay_views.setCurrentIndex(0)
        window.fit_replay()
        window.slider.setValue(window.slider.maximum())
        window.replay_lists.setCurrentIndex(0)
        QTest.qWait(350)
        assert window.replay_returned==100 and '已返场 100' in window.fleet_summary.text()
        save('03_班末已返场统计.png')

        choose_run(lambda r:r['run_id']=='34ef128f101e43c5bbccaba24811df18')
        assert window.vehicle_table.rowCount()==100
        window.replay_lists.setCurrentIndex(1)
        window.wait_filter.setText('装载排队')
        event=next(e for e in window.wait_model.rows if e.end-e.start<6)
        click_cell(window.wait_table,window.wait_model.index(window.wait_model.rows.index(event),0))
        assert event.start<=window.replay_time_s<event.end
        assert window.replay_3d.scene.selectedId==event.vehicle
        assert window.replay_3d.scene._index[event.vehicle]['state']=='queue_load'
        window.slider.setValue(window.slider.maximum())
        assert window.replay_returned==100
        assert all(sha(path)==digest for path,digest in snapshots.items())
        outcome={'passed':True,'research_fleet':100,'research_wait_filter_count':count,
                 'legacy_fleet':100,'legacy_short_wait_seconds':round(event.end-event.start,3),
                 'artifacts_verified_unchanged':len(tracked)}
    except Exception:
        outcome={'passed':False,'error':traceback.format_exc()}
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
