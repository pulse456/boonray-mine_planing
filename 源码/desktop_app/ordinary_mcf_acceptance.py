"""Verify the paired archive matrix, reuse, and ordinary-road replay in Qt."""
import traceback

from PySide6.QtTest import QTest

from core import read, write
from operations_insights import ResourceMatrix
from ordinary_mcf import CONTROL_LABEL, LABEL, PRESET
from ui import fill, table


def verify(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    errors=[]
    window.error=lambda error:errors.append(str(error))
    try:
        assert len(window.rows)==6
        assert window.preset.currentData()==PRESET
        assert not window.traffic_controls['truck_count'].isEnabled()
        assert not window.traffic_controls['shift_min'].isEnabled()
        initial_jobs=set((window.project.root/'jobs').glob('*.json'))
        window.run_traffic()
        assert window.result['parameters']['seed']==20883001 and window.result['parameters']['preset']==PRESET
        assert window.process is None and initial_jobs==set((window.project.root/'jobs').glob('*.json'))
        assert window.result['kpi']['eta_slot_diversions']==30
        window.audit_result()
        for _ in range(600):
            if window.process is None:
                break
            QTest.qWait(100)
        assert window.process is None and not errors,errors
        job=read(window.job_path)
        verdict=read(window.project.path(job['output']))
        assert verdict['audit']['passed'] and verdict['matches_saved']
        assert window.traffic_replay.holds and window.replay_total==100
        window.seek_replay_time(1260*60)
        assert window.replay_returned==100
        matrix=ResourceMatrix(window,table,fill)
        matrix.source.setCurrentIndex(matrix.source.findData('traffic'))
        matrix.road.setCurrentIndex(matrix.road.findData('ordinary'))
        assert matrix.showing_ordinary
        pair={r['label']:(cell,r) for cell,r in matrix.grid.items()
              if r['label'] in (LABEL,CONTROL_LABEL)}
        assert set(pair)=={LABEL,CONTROL_LABEL}
        for _,row in pair.values():
            assert row['counts']==[3,3]
            assert all(z['diagnostics']['waiting']>0 and z['diagnostics']['returned']==100 for z in row['entries'])
        assert pair[LABEL][1]['tonnes']==145002 and pair[CONTROL_LABEL][1]['tonnes']==144704
        matrix.matrix.setCurrentCell(*pair[LABEL][0])
        assert matrix.seeds.rowCount()==3 and matrix.seeds.item(0,8).text()=='37,028.4'
        matrix.show()
        QTest.qWait(500)
        assert matrix.grab().save(str(report.parent/'到铲预测归档对比矩阵.png'))
        matrix.close()
        outcome=dict(passed=True,audit=verdict,comparison={key:row['tonnes'] for key,(_,row) in pair.items()},
                     reuses_existing_run=True,returned=window.replay_returned)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc(),software_errors=errors)
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)


def verify_validation(window,app,report):
    report.parent.mkdir(parents=True,exist_ok=True)
    errors=[]
    window.error=lambda error:errors.append(str(error))
    try:
        seeds=list(range(20884001,20884006))
        assert len(window.rows)==10
        compare=read(window.project.root/'reports/到铲预测与选择性等待_五个验证班次配对.json')
        assert compare['validation_seeds']==seeds
        matrix=ResourceMatrix(window,table,fill)
        matrix.source.setCurrentIndex(matrix.source.findData('eta_validation'))
        assert matrix.showing_validation and matrix.seeds.rowCount()==5
        assert [int(matrix.seeds.item(i,0).text()) for i in range(5)]==seeds
        for i,expected in enumerate(compare['rows']):
            for j,key in enumerate(('total_tons','loading_wait_truck_min','total_wait_truck_min','returned'),1):
                digits=0 if j==4 else 1
                base,new=(expected[m][key] for m in ('selective','eta'))
                assert matrix.seeds.item(i,j).text()==f'{base:,.{digits}f} → {new:,.{digits}f}'
            assert ' → ' in matrix.seeds.item(i,5).text()
        matrix.show()
        QTest.qWait(550)
        assert matrix.grab().save(str(report.parent/'五个验证种子配对矩阵.png'))
        matrix.source.setCurrentIndex(matrix.source.findData('traffic'))
        matrix.road.setCurrentIndex(matrix.road.findData('ordinary'))
        row=next(k for k,v in matrix.grid.items() if v['label']==LABEL)
        matrix.matrix.setCurrentCell(*row)
        assert matrix.seeds.rowCount()==3
        assert [int(matrix.seeds.item(i,0).text()) for i in range(3)]==list(range(20883001,20883004))
        matrix.close()
        control=next(i for i,r in enumerate(window.rows) if r['run_id']=='validation_selective_20884001')
        window.run_select.setCurrentIndex(control)
        assert window.traffic_replay and window.replay_total==100
        window.audit_result()
        for _ in range(1200):
            if window.process is None:
                break
            QTest.qWait(100)
        assert window.process is None and not errors,errors
        job=read(window.job_path)
        verdict=read(window.project.path(job['output']))
        assert verdict['matches_saved']
        outcome=dict(passed=True,paired=5,legacy_exploration=3,replay_audit=verdict)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc(),software_errors=errors)
    write(report,outcome)
    app.exit(0 if outcome['passed'] else 1)
