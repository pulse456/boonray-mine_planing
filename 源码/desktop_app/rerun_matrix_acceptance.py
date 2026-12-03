"""Exercise the matrix and original replay files through the native UI."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import write


def exercise(window,folder):
    from rerun_catalog import GROUPS

    folder.mkdir(parents=True,exist_ok=True)
    project=window.project.file
    window.tabs.setCurrentIndex(6)
    matrix=window.product.show_resource_matrix()
    assert matrix.source.currentData()=='rerun'
    assert matrix.targets==dict(total_tons=174000,coal_tons=78300,spoil_tons=95700)
    assert len(matrix.reruns.rows)==696 and len(matrix.grid)==4
    assert len(matrix.recommended)==1 and matrix.recommended[0]['label']=='固定铲位'
    matrix.goals_only.setChecked(True)
    matrix.audit_only.setChecked(True)
    assert len(matrix.grid)==2
    QTest.qWait(350)
    assert matrix.grab().save(str(folder/'01_百车达标与审计.png'))

    def pick(group, predicate):
        matrix.rerun_group.setCurrentIndex(matrix.rerun_group.findData(group))
        key=next(k for k,r in matrix.grid.items() if predicate(r))
        matrix.matrix.setCurrentCell(*key)
        matrix.seeds.setCurrentCell(0,0)
        QTest.qWait(200)
        assert '班次总费用'==matrix.seeds.horizontalHeaderItem(4).text()
        assert matrix.replay_buttons[0].isEnabled()

    pick('resource',lambda r:r['label']=='Basic' and r['configuration']==(350,20,10,10))
    assert matrix.seeds.rowCount()==20 and '1.8220' in matrix.recommendation.text()
    assert matrix.seeds.item(0,4).toolTip()
    assert matrix.grab().save(str(folder/'02_扩容逐班费用.png'))
    matrix.open_replay(0)
    assert window.rerun_replay and window.project.file==project
    assert window.replay_total==350
    window.seek_replay_time(430*60)
    assert window.grab().save(str(folder/'03_扩容三维回放.png'))
    window.close_rerun_replay()
    assert window.rerun_replay is None

    matrix=window.product.show_resource_matrix()
    pick('traffic/validation/ordinary',lambda r:'到铲预测' in r['label'])
    matrix.open_replay(0)
    assert window.traffic_replay and window.replay_total==100
    window.close_rerun_replay()
    matrix=window.product.show_resource_matrix()
    pick('recovery/fault',lambda r:True)
    matrix.open_replay(0)
    assert len(window.replay['shared_facility_incidents'])==2
    window.seek_replay_time(150*60)
    assert any(mark['incident'] for mark in window.replay_3d.scene._traffic_markers)
    assert window.grab().save(str(folder/'04_设施停运三维回放.png'))
    window.close_rerun_replay()
    matrix=window.product.show_resource_matrix()
    pick('local_traffic',lambda r:r['configuration'][0].startswith('100车／480分钟 · 故障'))
    matrix.open_replay(0)
    assert len(window.traffic_replay.incidents)==4 and window.project.file==project
    window.close_rerun_replay()
    matrix=window.product.show_resource_matrix()
    matrix.source.setCurrentIndex(matrix.source.findData('v12'))
    assert not matrix.showing_rerun and matrix.grid
    matrix.close()
    return {'runs':len(matrix.reruns.rows),'groups':len(GROUPS),'project':str(project)}


def verify(window,application,target):
    import traceback
    try:
        outcome=dict(passed=True,**exercise(window,target.parent),version=application.applicationVersion())
    except Exception:
        outcome=dict(passed=False,traceback=traceback.format_exc())
    write(target,outcome)
    window.close()
    application.exit(0 if outcome['passed'] else 1)
