"""Verify the multi-window comparison on the packaged desktop program."""
from statistics import median
import traceback

from PySide6.QtTest import QTest
from core import sha, write


def verify_history_batch(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    try:
        paths=list((window.project.root/'runs').rglob('*'))
        checksums={path:sha(path) for path in paths if path.is_file()}
        panel=window.history_compare
        panel.load_batch()
        QTest.qWait(300)
        batch=panel.batch
        assert batch.vehicles==4 and batch.periods==3 and len(batch.clips)==10
        assert batch.roads and batch.stops and sum(len(rows) for _,rows in batch.swaps)==10
        assert window.replay_views.currentWidget() is panel
        assert panel.scope.isChecked() and panel.clip_select.count()==10
        for index in range(panel.clip_select.count()):
            panel.clip_select.setCurrentIndex(index)
            lower,upper=window.replay_bounds()
            assert 0<lower<upper<window.replay_end_s
            assert panel.sim.currentText()==batch.clips[index].spec['simulation']
            assert panel.map.vehicles['实车'].isVisible()
            assert panel.map.vehicles['仿真'].isVisible()
        window.slider.setValue(window.slider.maximum())
        assert window.replay_time_s==upper and panel.map.vehicles['实车'].isVisible()
        window.toggle_play()
        assert window.replay_time_s==lower
        window.toggle_play()
        window.seek_replay_time(upper-1)
        window.toggle_play()
        QTest.qWait(150)
        assert not window.play_timer.isActive()
        assert window.replay_time_s==upper and panel.map.vehicles['实车'].isVisible()
        panel.scope.setChecked(False)
        window.seek_replay_time(window.replay_end_s)
        assert '已超出采样区间' in panel.frame_info.text()
        assert not panel.map.vehicles['实车'].isVisible()
        assert window.grab().save(str(report.parent/'06_完整班次超出实车观测.png'))
        panel.scope.setChecked(True)
        panel.clip_select.setCurrentIndex(1)
        QTest.qWait(350)
        assert window.grab().save(str(report.parent/'01_多车时段回放与覆盖窗口.png'))
        dialog=panel.show_batch_summary()
        for index,filename in enumerate(['02_同向路段偏差.png','03_停留位置与等待.png',
                                         '04_换电前后SOC.png','05_标定复核线索.png']):
            dialog.views.setCurrentIndex(index)
            QTest.qWait(250)
            assert dialog.grab().save(str(report.parent/filename)),filename
        dialog.close()
        window.replay_views.setCurrentIndex(0)
        assert window.replay_bounds()==(0.,window.replay_end_s)
        assert window.replay_lists.isVisible() and window.vehicle_table.rowCount()==100
        assert all(sha(path)==digest for path,digest in checksums.items())
        outcome=dict(passed=True,vehicles=batch.vehicles,periods=batch.periods,clips=len(batch.clips),
                     points=batch.points,roads=batch.roads,
                     stops=[dict(location=label,actual=len(a),actual_median_s=median(r[1] for r in a) if a else None,
                                 simulation=len(b),simulation_median_s=median(r[1] for r in b) if b else None)
                            for label,(a,b) in batch.stops],
                     swaps=[dict(location=label,pairs=len(rows),
                                 medians=[median(r[n] for r in rows) for n in range(1,5)],
                                 actual_after_range=[min(r[2] for r in rows),max(r[2] for r in rows)])
                            for label,rows in batch.swaps],unchanged_saved_files=len(checksums))
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
