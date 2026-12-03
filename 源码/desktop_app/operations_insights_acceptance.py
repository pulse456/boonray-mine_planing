"""Native QA on archived results and the actual playback selection."""
import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from bottlenecks import Interval, _disjoint
from core import Project, read, sha, write
from locations import SOFTWARE_HOME


def verify_insights(window,app,target):
    target.parent.mkdir(parents=True,exist_ok=True)

    def capture(widget,name):
        QTest.qWait(275)
        assert widget.grab().save(str(target.parent/(name+'.png'))),name

    try:
        watched={file:sha(file) for name in ('models','runs') for file in
                 (window.project.root/name).rglob('*') if file.is_file()}
        watch_meta=sha(window.project.file)
        overlapping=[Interval('排队','装载排队','V','FAC',0,10),
                      Interval('装载','装载作业','V','FAC',5,15)]
        assert [(x.category,x.start,x.end) for x in _disjoint(overlapping)]==[('排队',0,5),('装载',5,15)]
        assert window.traffic_replay and window.replay_total==100
        window.tabs.setCurrentIndex(3);window.replay_views.setCurrentIndex(0)
        QTest.mouseClick(window.bottleneck_button,Qt.MouseButton.LeftButton)
        QTest.qWait(200)
        bottleneck=window.bottleneck_dialog
        assert bottleneck.isVisible()
        assert all(bottleneck.events[k] for k in ('行驶','装载','卸载','排队','换电'))
        event_totals={k:sum(e.seconds for e in v) for k,v in bottleneck.events.items()}
        assert sum(event_totals.values())<=window.replay_total*window.replay_end_s
        rows=sorted((e for entries in bottleneck.events.values() for e in entries),key=lambda e:(e.vehicle,e.start))
        assert all(a.vehicle!=b.vehicle or a.end<=b.start+1e-8 for a,b in zip(rows,rows[1:]))
        bottleneck.location.setText('换电')
        assert bottleneck.model.rows and all(e.activity=='换电排队' for e in bottleneck.model.rows)
        capture(bottleneck,'01_班次瓶颈构成与换电排队')
        bottleneck.location.clear()
        bottleneck.summary.setCurrentCell(bottleneck.categories.index('换电'),0)
        event=bottleneck.model.rows[0]
        bottleneck.vehicle.setText(event.vehicle)
        assert bottleneck.model.rows[0]==event
        index=bottleneck.model.index(0,0)
        QTest.mouseClick(bottleneck.detail.viewport(),Qt.MouseButton.LeftButton,pos=bottleneck.detail.visualRect(index).center())
        QTest.qWait(400)
        assert not bottleneck.isVisible() and abs(window.replay_time_s-event.seek_time)<1e-8
        assert window.replay_3d.scene._selected==event.vehicle
        assert window.replay_vehicle_rows[event.vehicle]['location']==event.place
        assert window.replay_vehicle_rows[event.vehicle]['state']=='swapping'
        assert event.place in window.details.toPlainText() and '换电作业' in window.details.toPlainText()
        capture(window,'02_换电作业跳转车辆与设施')

        window.tabs.setCurrentIndex(window.product.planning_index)
        matrix=window.product.show_resource_matrix()
        matrix.source.setCurrentIndex(matrix.source.findData('v12'))
        assert matrix.matrix.rowCount()==3 and matrix.matrix.columnCount()==6
        extended=bool(matrix.archive.get('extension'))
        assert matrix.seeds.rowCount()==20 and len(matrix.grid)==(15 if extended else 9)
        matrix.shade.setCurrentIndex(matrix.shade.findData('cost'))
        matrix.matrix.setCurrentCell(2,5)
        assert matrix.seeds.rowCount()==20 and matrix.seeds.item(0,3).text()=='通过'
        capture(matrix,'03_煤剥混合资源矩阵')
        matrix.case.setCurrentIndex(matrix.case.findData('spoil'))
        assert matrix.matrix.rowCount()==2 and len(matrix.grid)==(10 if extended else 7)
        matrix.shade.setCurrentIndex(matrix.shade.findData('audit'))
        matrix.matrix.setCurrentCell(1,5)
        assert matrix.seeds.rowCount()==20
        capture(matrix,'04_全剥离矩阵与逐种子审计')
        if matrix.traffic_archive:
            matrix.source.setCurrentIndex(matrix.source.findData('traffic'))
            assert matrix.road.isVisible() and not matrix.case.isVisible()
            assert matrix.matrix.rowCount()==1 and matrix.matrix.columnCount()==6
            for column, expected in enumerate([143813,144215.5,144236.5,144236.5,144704],1):
                matrix.matrix.setCurrentCell(0,column)
                current=matrix.grid[0,column]
                assert current['tonnes']==expected and current['counts']==[3,3]
                assert matrix.seeds.rowCount()==3 and matrix.seeds.item(0,6).text()=='通过'
            assert current['label']=='选择性等待＋MCF'
            assert [entry['seed'] for entry in current['entries']]==[20883001,20883002,20883003]
            assert [entry['tonnes'] for entry in current['entries']]==[144985.5,144451.5,144675]
            assert sum(len(c['records']) for c in matrix.traffic_archive['cells'])==30
            capture(matrix,'05_普通道路与短窗微批')
            matrix.road.setCurrentIndex(matrix.road.findData('narrow'))
            assert matrix.matrix.rowCount()==1 and matrix.matrix.columnCount()==6
            matrix.matrix.setCurrentCell(0,2)
            assert matrix.grid[0,2]['tonnes']==139773
            assert matrix.seeds.rowCount()==3
            for column, label, tonnes in ((4,'方向感知版',140971),(5,'窄路方向感知分流＋MCF',142448)):
                matrix.matrix.setCurrentCell(0,column)
                current=matrix.grid[0,column]
                assert current['label']==label and current['tonnes']==tonnes and current['counts']==[3,3]
                assert matrix.seeds.rowCount()==3 and matrix.seeds.columnCount()==10
                assert matrix.seeds.item(0,8).text()!='—' and matrix.seeds.item(0,9).text()!='—'
                assert 'S00110@99' in matrix.seeds.item(0,8).toolTip()
            capture(matrix,'06_窄路协调与返场')
            matrix.source.setCurrentIndex(matrix.source.findData('narrow_stress'))
            assert not matrix.road.isVisible() and not matrix.case.isVisible()
            assert matrix.matrix.rowCount()==1 and matrix.matrix.columnCount()==5
            for column, tonnes in enumerate((144056.25,142947.375,143550.375,143214.75),1):
                matrix.matrix.setCurrentCell(0,column)
                current=matrix.grid[0,column]
                assert current['tonnes']==tonnes and current['counts']==[4,4]
                assert [entry['seed'] for entry in current['entries']]==list(range(20884002,20884006))
                assert matrix.seeds.rowCount()==4 and matrix.seeds.columnCount()==10
                assert '通过'==matrix.seeds.item(3,6).text() and current['context'] in matrix.cell_caption.text()
            capture(matrix,'07_窄路压力测试与逐种子明细')
            matrix.source.setCurrentIndex(matrix.source.findData('v12'))
            assert matrix.case.isVisible() and not matrix.road.isVisible()
            assert matrix.seeds.rowCount()==20 and matrix.seeds.columnCount()==6
        matrix.close()

        root=SOFTWARE_HOME.parent/'矿山运营决策支持软件'/'项目数据'/'V4资源测算示例_费率为演示假设'
        from operations_insights import local_cells
        if (root/'project.json').is_file():
            local=Project(root/'project.json',recover=False)
            sample=read(sorted((root/'campaigns').glob('*.json'))[0])
            cells=local_cells(local,sample)
            assert {a['configuration'][0] for a in cells}=={100,120} and all(a['cost'] is not None for a in cells)

        legacy_index=next(i for i,r in enumerate(window.rows) if r.get('engine') is None)
        window.run_select.setCurrentIndex(legacy_index)
        window.tabs.setCurrentIndex(3)
        legacy=window.show_bottlenecks()
        assert legacy.events['行驶'] and legacy.events['装载'] and legacy.events['卸载']
        legacy.close()
        assert all(sha(file)==value for file,value in watched.items()) and sha(window.project.file)==watch_meta
        outcome=dict(passed=True,packaged=bool(getattr(sys,'frozen',False)),bottleneck_truck_hours={k:v/3600 for k,v in event_totals.items()},
                     jumped_to=dict(vehicle=event.vehicle,location=event.place,seconds=event.seek_time),
                     matrix_records=sum(len(c['entries']) for c in matrix.archive['cells']),
                     traffic_matrix_records=sum(len(c['records']) for c in matrix.traffic_archive['cells']) if matrix.traffic_archive else 0,
                     narrow_stress_records=sum(len(c['records']) for c in matrix.traffic_archive['narrow_stress']['cells']) if matrix.traffic_archive else 0,
                     unchanged_project_files=len(watched)+1,new_simulations=0)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(target,outcome)
    app.exit(0 if outcome['passed'] else 1)
