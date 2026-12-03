"""Drive the real Qt application lifecycle, including its worker and native PDF export."""
from pathlib import Path
import os
import sys
import time
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from core import Project,read,write,sha
from ui import MainWindow


def main():
    app=QApplication([])
    folder=Path('D:/矿山运营项目/工程验收/原生界面操作验收')
    p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
    window=MainWindow();window.open_project(p.file);window.show();app.processEvents()
    errors=[]
    QMessageBox.warning=lambda *args:errors.append(str(args[-1]))
    def wait_job(timeout=240):
        deadline=time.monotonic()+timeout
        while window.process is not None and time.monotonic()<deadline:
            app.processEvents();time.sleep(.03)
        app.processEvents();assert window.process is None,'GUI job timeout'
        assert not errors,errors
    window.query_route();wait_job()
    assert window.map.route_item is not None
    window.tabs.setCurrentIndex(1)
    window.inputs['truck_count'].setValue(12);window.inputs['shift_min'].setValue(180.);window.inputs['seed'].setValue(20880072)
    window.run_scenario();wait_job()
    assert window.result and window.result['audit']['passed']
    run_id=window.result['run_id'];before=sha(p.root/f'runs/{run_id}/result.json')
    assert window.replay and window.vehicle_table.rowCount()==12
    window.slider.setValue(600);app.processEvents()
    window.costs['vehicle_fee_per_hour'].setText('10');window.costs['energy_price_per_kwh'].setText('1')
    window.reprice();assert window.valuation['total'] is not None
    assert sha(p.root/f'runs/{run_id}/result.json')==before
    out=p.root/'reports'
    QFileDialog.getExistingDirectory=lambda *args:str(out)
    window.export_result();assert len(list(out.glob('*.pdf')))==1
    window.audit_result();wait_job()
    assert '一致' in window.audit_summary.text()
    shots=Path(__file__).parent/'verification'
    for tab,name in [(0,'route'),(1,'scenario'),(2,'results'),(3,'replay')]:
        window.tabs.setCurrentIndex(tab);app.processEvents();window.grab().save(str(shots/f'ui_{name}.png'))
    # Exercise cancellation without claiming a cancelled run as completed.
    window.inputs['truck_count'].setValue(100);window.inputs['shift_min'].setValue(1260)
    window.run_scenario();app.processEvents();time.sleep(.3);window.cancel_job();wait_job()
    jobs=[read(p) for p in (p.root/'jobs').glob('*.json')]
    assert any(j['state']=='cancelled' for j in jobs)
    write(shots/'native_ui.json',{'passed':True,'project':str(p.file),'run_id':run_id,
          'route_highlight':True,'real_gui_worker_run':True,'replay_vehicle_count':12,'pdf_export':True,
          'independent_reaudit':True,'reprice_preserves_result':True,'cancellation':True,'errors':errors})
    window.close();app.processEvents();print('Native UI lifecycle passed')


if __name__=='__main__':main()
