"""Exercise the saved resource decision flow and capture the real Windows UI."""
import traceback

from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox,QDoubleSpinBox,QPushButton

from core import sha,write
from resource_decision import capacity_gain,inspect_cell


def verify(w,app,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    errors=[]
    w.error=lambda error:errors.append(str(error))
    try:
        p=w.project
        assert p.root.name.startswith('煤剥混合_100车示例')
        watched={file:sha(file) for name in ('runs','models','campaigns','jobs')
                 for file in (p.root/name).rglob('*') if file.is_file()}
        watched[p.file]=sha(p.file)

        def capture(widget,name):
            QTest.qWait(280)
            assert widget.grab().save(str(target.parent/f'{name}.png'))

        def adjust(matrix,total):
            def fill():
                dialog=app.activeModalWidget()
                fields=dialog.findChildren(QDoubleSpinBox)
                assert [field.value() for field in fields][1:]==[25000.,35000.]
                fields[0].setValue(total)
                QTest.mouseClick(dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok),Qt.MouseButton.LeftButton)
            QTimer.singleShot(160,fill)
            QTest.mouseClick(matrix.goal_button,Qt.MouseButton.LeftButton)

        w.tabs.setCurrentIndex(w.product.planning_index)
        w.product.load_campaign(); capture(w,'01_载入已有百车比较')
        decision=next(button for button in w.findChildren(QPushButton) if button.text()=='本批次达标与增容')
        QTest.mouseClick(decision,Qt.MouseButton.LeftButton)
        matrix=w.product.resource_matrix
        matrix.resize(1240,813)
        assert len(matrix.grid)==2 and matrix.targets==dict(total_tons=60000.,coal_tons=25000.,spoil_tons=35000.)
        assert len(matrix.recommended)==1 and matrix.recommended[0]['configuration']==[100,10,5,6]
        assert '2.4987' in matrix.recommendation.text()
        base,expanded=sorted(matrix.grid.values(),key=lambda row:row['configuration'])
        assert capacity_gain(base,expanded)==dict(tonnes=400.,coal=300.,spoil=100.,count=1,percent=100*400/72100.)
        assert all(row['joint_passes']==1 and row['audit_pass'] for row in (base,expanded))
        assert len(expanded['facilities']['shovels'])==10 and len(expanded['facilities']['stations'])==5
        assert 'EXAMPLE_COAL_01' in expanded['facilities']['shovels']
        capture(matrix,'02_三个目标与最低单位费用')
        adjust(matrix,72300.)
        QTest.mouseClick(matrix.goals_only,Qt.MouseButton.LeftButton)
        QTest.mouseClick(matrix.audit_only,Qt.MouseButton.LeftButton)
        assert len(matrix.grid)==1 and matrix.goals_only.isChecked() and matrix.audit_only.isChecked()
        assert matrix.seeds.rowCount()==1 and '达标'==matrix.seeds.item(0,8).text()
        capture(matrix,'03_收紧总运量并筛选达标与审计')
        detail=matrix.open_capacity();assert detail is not None
        assert '+400.0 t' in detail.gain.text() and '采煤 +300.0 t' in detail.changed.text()
        assert detail.facilities[0].rowCount()==10 and detail.facilities[1].rowCount()==5
        capture(detail,'04_实际启用设施与增容增运量');detail.close()

        # The live archive offers 500 complete results, including V12 expansions.
        matrix.source.setCurrentIndex(matrix.source.findData('v12'))
        matrix.goals_only.setChecked(False);matrix.audit_only.setChecked(False)
        assert len(matrix.grid)==15 and all(len(row['entries'])==20 for row in matrix.grid.values())
        large=next(key for key,row in matrix.grid.items() if row['configuration']==[210,15,6,10] and row['method']=='basic')
        matrix.matrix.setCurrentCell(*large)
        detail=matrix.open_capacity()
        assert '+90,675.0 t' in detail.gain.text() and detail.facilities[1].rowCount()==6
        capture(detail,'05_扩容归档_新增电铲和换电站');detail.close();matrix.close()

        # With a failed audit or a missing goal, a low cost cannot be recommended.
        rejected={**expanded,'entries':[{**expanded['entries'][0],'audit':False}]}
        assert not inspect_cell(rejected,dict(total_tons=1,coal_tons=1,spoil_tons=1))['eligible']
        assert not inspect_cell(expanded,dict(total_tons=1,coal_tons=1))['eligible']
        assert not errors and w.process is None and all(sha(file)==digest for file,digest in watched.items()),errors
        assert set((p.root/'jobs').glob('*.json'))=={file for file in watched if file.parent==p.root/'jobs'}
        outcome=dict(passed=True,source='saved project campaign and V12 archive',target_total_demo_t=72300,
                     best=[100,10,5,6],unit_cost=2.4987084121487326,extra_t=400,simulations=0)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc(),ui_errors=errors)
    write(target,outcome);app.exit(0 if outcome['passed'] else 1)
