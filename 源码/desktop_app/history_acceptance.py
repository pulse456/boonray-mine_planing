"""Read-only exercise of real GPS/SOC and the saved traffic replay."""
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import ASSETS, read, sha, write


def verify_history(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    paths=[window.project.path(row['replay_file']) for row in window.rows]
    paths.extend(window.project.root/'runs'/row['run_id']/'result.json' for row in window.rows)
    checksums={p:sha(p) for p in paths}

    def capture(filename):
        QTest.qWait(475)
        assert window.grab().save(str(report.parent/filename)),filename

    def click(table,row,column):
        item=table.item(row,column);table.scrollToItem(item)
        QTest.qWait(100)
        QTest.mouseClick(table.viewport(),Qt.MouseButton.LeftButton,pos=table.visualItemRect(item).center())
        QTest.qWait(150)

    try:
        panel=window.history_compare
        spec=read(ASSETS/'history_replay/sample.json')
        panel.load_demo()
        QTest.qWait(250)
        assert window.replay_views.currentWidget() is panel
        assert window.result['run_id']==spec['run_id']
        assert not window.replay_lists.isVisible()
        assert panel.swap_table.rowCount()==2
        assert [panel.swap_table.item(0,i).text() for i in range(1,4)]==['FAC_024','32.4','90.8']
        service=next(row for row in window.traffic_replay.service[spec['vehicle']].rows
                     if row['kind']=='swapping' and row['end_s']==spec['start_s'])
        assert [panel.swap_table.item(1,i).text() for i in range(1,4)]==['FAC_024',f'{service["returned_soc"]:.1f}','100.0']
        assert panel.map.vehicles['实车'].isVisible() and panel.map.vehicles['仿真'].isVisible()
        assert '90.8%' in panel.frame_info.text() and '100.0%' in panel.frame_info.text()
        capture('01_同屏回放与换电SOC.png')

        panel.metrics.setCurrentIndex(0)
        roads=panel.road_table
        shared=sum(roads.item(i,1).text()!='—' and roads.item(i,2).text()!='—' for i in range(roads.rowCount()))
        assert shared>=3
        click(roads,0,0)
        assert panel.map.route_item is not None
        capture('02_同方向路段行驶时间.png')

        panel.metrics.setCurrentIndex(1)
        stops=panel.stop_table
        actual=[i for i in range(stops.rowCount()) if stops.item(i,0).text()=='实车']
        simulated=[i for i in range(stops.rowCount()) if stops.item(i,0).text()=='仿真']
        assert actual and simulated
        assert all('原因未判定' in stops.item(i,4).text() for i in actual)
        click(stops,actual[0],0)
        assert abs(window.replay_time_s-panel.jump_rows[stops][actual[0]][0])<.01
        capture('03_实车停留与仿真候车.png')

        panel.scope.setChecked(False)
        window.seek_replay_time(0.)
        assert not panel.map.vehicles['实车'].isVisible()
        window.replay_views.setCurrentIndex(0)
        assert window.replay_lists.isVisible() and window.vehicle_table.rowCount()==100
        assert all(sha(path)==digest for path,digest in checksums.items())
        outcome=dict(passed=True,actual_points=len(panel.track.samples),sample_simulation=panel.sim.currentText(),
                     matched_moving_points=sum(m is not None for m in panel.track.matches),
                     shared_directed_roads=shared,actual_stop_rows=len(actual),simulation_wait_rows=len(simulated),
                     unchanged_saved_files=len(paths))
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
