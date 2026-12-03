"""Validate archive navigation and calculations without running a simulation."""
import csv
import sys
import traceback

from PySide6.QtTest import QTest

from core import sha, write


def verify_study(window, app, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    watched = {p: sha(p) for p in window.project.root.rglob('*')
               if p.is_file() and p.name != '.desktop.lock'} if window.project else {}
    try:
        workspace = window.product.study
        workspace.load()
        root = window.tree.topLevelItem(0)
        item = next(root.child(i) for i in range(root.childCount())
                    if root.child(i).text(0) == '研究实验')
        window.tree_clicked(item, 0)
        app.processEvents()
        assert window.tabs.currentIndex() == window.product.study_index
        assert workspace.cycle_table.item(4, 3).text() == '139,773.0'
        assert workspace.cycle_table.item(0, 5).text() == '2/3'
        assert workspace.cycle_table.item(4, 4).text() == '300/300'
        assert workspace.cycle_summary.text().find('-4.6%') != -1
        workspace.cycle_seed.setCurrentIndex(2)
        assert len(workspace.current_export['dispatch']) == 5
        assert workspace.cycle_table.item(0, 4).text() == '99/100'
        workspace.cycle_seed.setCurrentIndex(0)
        workspace.traffic_select.setCurrentIndex(2)
        assert workspace.traffic_table.rowCount() == 18
        workspace.road_cluster.setCurrentIndex(1)
        workspace.road_load.setCurrentIndex(1)
        assert 0 < workspace.road_table.rowCount() < 276
        assert len(workspace.road_map.markers) == workspace.road_table.rowCount()
        workspace.export('road_clusters', target.parent / 'sample.csv')
        with (target.parent / 'sample.csv').open(encoding='utf-8-sig') as handle:
            records = list(csv.DictReader(handle))
        assert all(r['cluster'] == '1' and r['payload_state'] == 'empty' for r in records)
        workspace.road_cluster.setCurrentIndex(0)
        workspace.road_load.setCurrentIndex(0)
        assert workspace.road_table.rowCount() == 276
        assert workspace.cost_table.item(0, 5).text() == '6.026'
        assert workspace.cost_table.item(3, 5).text() == '4.102'
        workspace.cost_mode.setCurrentIndex(1)
        assert workspace.cost_table.rowCount() > 0
        workspace.cost_mode.setCurrentIndex(0)
        assert workspace.payload_table.rowCount() == 10
        for i, name in enumerate(('dispatch', 'traffic', 'roads', 'tyres', 'payload', 'sources')):
            workspace.pages.setCurrentIndex(i)
            app.processEvents()
            QTest.qWait(150)
            assert window.grab().save(str(target.parent / f'{name}.png'))
        assert all(sha(p) == digest for p, digest in watched.items())
        assert window.process is None
        write(target, {'passed': True, 'packaged': bool(getattr(sys, 'frozen', False)),
                       'project': bool(window.project), 'project_files_unchanged': len(watched),
                       'archive_tabs': workspace.pages.count(), 'new_simulations': 0})
        window.close()
        app.quit()
    except Exception:
        write(target, {'passed': False, 'error': traceback.format_exc()})
        window.close()
        app.exit(2)
