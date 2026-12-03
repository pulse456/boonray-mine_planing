"""Exercise multi-date review filters and capture the running desktop app."""
from collections import Counter
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import sha, write


def verify_facility_navigation(window,folder):
    tree=window.tree
    project=tree.topLevelItem(0)
    pages={project.child(i).text(0):project.child(i) for i in range(project.childCount())}
    assert '冻结模型与资源' not in pages
    assert all(item.childCount()==0 for item in pages.values())

    def open_page(name):
        item=pages[name]
        tree.scrollToItem(item)
        QTest.mouseClick(tree.viewport(),Qt.MouseButton.LeftButton,pos=tree.visualItemRect(item).center())
        QTest.qWait(100)

    open_page('矿场与路线')
    assert window.tabs.currentIndex()==0 and window.details.isVisible()
    facility=next(f for f in window.mine['facilities'] if f['id']=='FAC_001')
    marker=next(item for item in window.map.scene().items()
                if item.data(0) and item.data(0).get('id')==facility['id'])
    pos=window.map.mapFromScene(marker.scenePos())
    assert window.map.viewport().rect().contains(pos)
    QTest.mouseClick(window.map.viewport(),Qt.MouseButton.LeftButton,pos=pos)
    assert facility['id'] in window.details.toPlainText()
    assert window.grab().save(str(folder/'00_精简侧栏与地图设施属性.png'))

    open_page('道路与设施编辑')
    assert window.tabs.currentIndex()==4
    editor=window.editor
    editor.forms.setCurrentIndex(2)
    editor.facilities.setCurrentIndex(editor.facilities.findData(facility['id']))
    assert editor.fac_id.text()==facility['id'] and editor.fac_label.text()==facility['label']


def verify_history_review(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    try:
        before={p:sha(p) for folder in ('runs','models')
                for p in (window.project.root/folder).rglob('*') if p.is_file()}
        verify_facility_navigation(window,report.parent)
        panel=window.history_compare
        panel.load_batch()
        QTest.qWait(350)
        panel.clip_select.setCurrentIndex(1)
        assert '历史换电点 2' in [panel.swap_table.item(r,1).text() for r in range(panel.swap_table.rowCount())]
        QTest.qWait(150)
        assert panel.scope.isChecked()
        assert panel.map.vehicles['实车'].isVisible() and panel.map.vehicles['仿真'].isVisible()
        assert window.grab().save(str(report.parent/'01_多日核查入口.png'))
        QTest.mouseClick(panel.review_button,Qt.MouseButton.LeftButton)
        QTest.qWait(300)
        dialog=panel.review_dialog
        assert dialog.isVisible()
        assert dialog.date.count()==8 and len(dialog.road_data)==30
        assert len(dialog.station_data)==6+len(dialog.data['historical_sites'])
        assert dialog.data['historical_sites']
        road_all=list(dialog.road_data);station_all=list(dialog.station_data)
        assert sum(r['verdict'].startswith('持续') for r in road_all)==10
        assert dialog.grab().save(str(report.parent/'02_同向空重载与时段偏差.png'))

        dialog.date.setCurrentIndex(dialog.date.findData('2026-06-12'))
        dialog.period.setCurrentIndex(dialog.period.findData(1))
        dialog.load.setCurrentIndex(dialog.load.findData('empty'))
        assert len(dialog.road_data)==5 and len(dialog.road_data[0]['daily'])<=1
        assert all((r['period'],r['load'],r['direction'])==(1,'empty','ba') for r in dialog.road_data)
        assert all(d[0]=='2026-06-12' for r in dialog.road_data for d in r['daily'])
        assert dialog.grab().save(str(report.parent/'03_日期时段与空载筛选.png'))
        dialog.watch.setChecked(False)
        dialog.direction.setCurrentIndex(dialog.direction.findData('ab'))
        assert dialog.road_data and all(r['direction']=='ab' for r in dialog.road_data)
        dialog.reset.click()
        assert dialog.date.currentIndex()==0 and dialog.watch.isChecked() and len(dialog.road_data)==30

        dialog.tabs.setCurrentIndex(1)
        assert sum(r['count'] for r in station_all)==318
        assert next(r for r in station_all if r['station']=='FAC_024')['count']>0
        QTest.qWait(200)
        assert dialog.grab().save(str(report.parent/'04_物理站与换后SOC.png'))
        dialog.station.setCurrentIndex(dialog.station.findData('FAC_023'))
        assert len(dialog.station_data)==1 and dialog.station_data[0]['station']=='FAC_023'
        assert dialog.station_data[0]['sim_n']>0 and dialog.events.rowCount()==0
        historical=dialog.data['historical_sites'][0]
        dialog.station.setCurrentIndex(dialog.station.findData(historical))
        assert len(dialog.station_data)==1 and dialog.station_data[0]['station']==historical
        assert dialog.station_data[0]['sim_n']==0
        assert dialog.events.rowCount()>0
        QTest.qWait(200)
        assert dialog.grab().save(str(report.parent/'06_历史换电点单独筛选.png'))
        dialog.reset.click()
        dialog.tabs.setCurrentIndex(2)
        QTest.qWait(200)
        assert dialog.grab().save(str(report.parent/'05_标定复核建议.png'))
        dialog.close()

        assert all(sha(p)==value for p,value in before.items())
        unknown=next(r['events'] for r in station_all if not r['station'])
        outcome=dict(passed=True,facility_navigation_verified=True,archive=dialog.data['run_id'],vehicles=dialog.data['vehicles'],
                     dates=dialog.data['active_dates'],unchanged_files=len(before),
                     rows=road_all,stations=[{k:v for k,v in r.items() if k!='events'} for r in station_all],
                     unmatched_over_65m=sum(e[4]>65 for e in unknown),
                     unmatched_nearest=dict(Counter(e[6] for e in unknown)))
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
