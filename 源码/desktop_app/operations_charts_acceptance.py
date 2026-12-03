"""Exercise the read-only chart workflow using saved replay and matrix data."""
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import sha, write
from ordinary_mcf import LABEL


def verify(window, app, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        watched = {path: sha(path) for directory in ('runs','models')
                   for path in (window.project.root/directory).rglob('*') if path.is_file()}
        watched[window.project.file] = sha(window.project.file)

        def capture(widget, name):
            QTest.qWait(360)
            assert widget.grab().save(str(target.parent/name))

        window.tabs.setCurrentIndex(window.product.planning_index)
        matrix = window.product.show_resource_matrix()
        matrix.source.setCurrentIndex(matrix.source.findData('v12'))
        chart = matrix.open_charts()
        capture(chart,'01_资源配置运量与费用.png')
        assert chart.plot.mode == 'tradeoff' and len(chart.plot.hits) == 15
        hit = next(hit for hit in chart.plot.hits if hit[2] == (2,5))
        QTest.mouseClick(chart.plot,Qt.MouseButton.LeftButton,pos=hit[0].center().toPoint())
        assert not chart.isVisible() and matrix.matrix.currentRow() == 2 and matrix.matrix.currentColumn() == 5

        matrix.source.setCurrentIndex(matrix.source.findData('eta_validation'))
        chart = matrix.open_charts()
        capture(chart,'02_五班验证运量差值.png')
        assert chart.plot.mode == 'paired' and chart.plot.rows[chart.plot.selected]['label'] == LABEL
        assert len(chart.plot.hits) == 5 and '+303.3 t' in chart.hint.text()
        hit = next(hit for hit in chart.plot.hits if hit[2] == 20884005)
        QTest.mouseClick(chart.plot,Qt.MouseButton.LeftButton,pos=hit[0].center().toPoint())
        assert matrix.seeds.item(matrix.seeds.currentRow(),0).text() == '20884005'
        matrix.source.setCurrentIndex(matrix.source.findData('traffic'))
        matrix.road.setCurrentIndex(matrix.road.findData('ordinary'))
        assert matrix.seeds.rowCount() == 3 and matrix.seeds.item(0,0).text() == '20883001'

        matrix.source.setCurrentIndex(matrix.source.findData('recovery'))
        assert len(matrix.grid) == 4 and matrix.seeds.rowCount() == 20
        capture(matrix,'03_设施停运与换电站复运.png')
        matrix.matrix.setCurrentCell(0,3)
        chart = matrix.open_charts()
        chart.measurement.setCurrentIndex(next(i for i in range(chart.measurement.count()) if chart.measurement.itemData(i)[0]=='swap_wait'))
        capture(chart,'04_复运策略逐班换电等待差值.png')
        assert len(chart.plot.hits) == 20 and '换电等待' in chart.hint.text()
        assert '-39.7 车·min' in chart.hint.text()
        chart.close()
        matrix.recovery_arm.setCurrentIndex(matrix.recovery_arm.findData('normal'))
        assert len(matrix.grid) == 2 and matrix.seeds.rowCount() == 20
        matrix.close()

        window.tabs.setCurrentIndex(3)
        window.replay_views.setCurrentIndex(0)
        QTest.mouseClick(window.bottleneck_button,Qt.MouseButton.LeftButton)
        bottleneck=window.bottleneck_dialog
        capture(bottleneck,'05_班次车时构成与活动明细.png')
        i=bottleneck.categories.index('换电')
        hit=next(hit for hit in reversed(bottleneck.activity_strip.hits) if hit[2] == i)
        QTest.mouseClick(bottleneck.activity_strip,Qt.MouseButton.LeftButton,pos=hit[0].center().toPoint())
        assert bottleneck.summary.currentRow() == i and bottleneck.model.rows
        assert all(row.category == '换电' for row in bottleneck.model.rows)
        event=bottleneck.model.rows[0]
        index=bottleneck.model.index(0,0)
        QTest.mouseClick(bottleneck.detail.viewport(),Qt.MouseButton.LeftButton,pos=bottleneck.detail.visualRect(index).center())
        assert abs(window.replay_time_s-event.seek_time)<1e-8
        assert window.replay_3d.scene._selected == event.vehicle
        assert window.process is None and all(sha(path) == digest for path,digest in watched.items())
        report=dict(passed=True, charts=3, recovery_fault=80, recovery_normal=40, simulation_started=False)
    except Exception:
        report=dict(passed=False, error=traceback.format_exc())
    write(target,report)
    app.exit(0 if report['passed'] else 1)
