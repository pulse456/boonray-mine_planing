"""Presentation acceptance against an existing full-shift replay; no simulation reruns."""
import time,math,json,hashlib
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from core import DEFAULT_PROJECTS,read,write,sha
from ui import MainWindow


def main():
    app=QApplication([]);w=MainWindow();w.resize(1600,1000)
    folder=DEFAULT_PROJECTS/'工程验收/三维回放只读验收';protected={str(p):sha(p) for p in folder.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    w.open_project(folder/'project.json');w.tabs.setCurrentIndex(3);w.show()
    def events(ms=800):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:app.processEvents();time.sleep(.01)
    events(1800);view=w.replay_3d;root=view.quick.rootObject();assert root and not view.qml_errors,view.qml_errors
    assert len(view.scene._vehicles)==100
    w.slider.setValue(6000);events();snap={v['id']:dict(v) for v in view.scene._vehicles}
    assert w.replay_clock.text()=='600.0 min'
    projections=[root.vehicleScreen(tid) for tid in snap]
    assert max(p.x() for p in projections)-min(p.x() for p in projections)>50,'Vehicle positions collapsed in the QML conversion'
    for i in range(w.vehicle_table.rowCount()):
        tid=w.vehicle_table.item(i,0).text();assert abs(snap[tid]['soc']-float(w.vehicle_table.item(i,3).text()))<.006
    # Rotate and zoom through the public camera controls; data must stay fixed.
    old_yaw=root.property('yaw');QTest.mousePress(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(360,210));QTest.mouseMove(view.quick,QPoint(425,235),40);QTest.mouseRelease(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(425,235));events()
    assert root.property('yaw')!=old_yaw
    before=root.property('distance');root.setProperty('distance',before*.8);events();assert root.property('distance')<before
    assert view.scene._vehicles==list(snap.values())
    view.camera('overview');events();Path('verification').mkdir(exist_ok=True);view.quick.grabFramebuffer().save('verification/3d_overview_v3.png');w.grab().save('verification/ui_3d_v3.png')
    # Click a projected vehicle tag, not a synthetic selection bypass.
    picked=None
    for tid in snap:
        p=root.vehicleScreen(tid)
        if 330<p.x()<view.quick.width()-100 and 90<p.y()<view.quick.height()-40:
            QTest.mouseClick(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(int(p.x()),int(p.y()-12)));events(100)
            if view.scene._selected:picked=view.scene._selected;break
    assert picked,'Vehicle picking did not select a projected truck'
    assert picked in w.details.toPlainText() and 'SOC' in w.details.toPlainText()
    selected_soc=view.scene._index[picked]['soc'];view.camera('follow');events();assert root.property('selectedTruck') is not None
    view.quick.grabFramebuffer().save('verification/3d_follow_v3.png')
    start=time.perf_counter();w.slider.setValue(6020);events(50);elapsed=time.perf_counter()-start
    assert abs(view.scene._index[picked]['soc']-float(w.vehicle_table.item(list(w.replay['initial_trucks']).index(picked),3).text()))<.006
    assert w.details.toPlainText().find(picked)>=0
    # Same slider drives both views, backwards seeks and endpoints included.
    for t in [0,4500,w.slider.maximum(),6000]:
        w.slider.setValue(t);events(80);assert len(w.replay_map.vehicles)==100 and len(view.scene._vehicles)==100
        assert all(math.isfinite(v['y']) and -1e-6<=v['soc']<=100.000001 for v in view.scene._vehicles)
    w.replay_views.setCurrentIndex(1);events();assert w.replay_map.isVisible()
    w.tabs.setCurrentIndex(4);events();assert w.editor.isVisible()
    w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);view.camera('overview');events()
    assert all(sha(p)==digest for p,digest in protected.items())
    write('verification/native_3d_v3.json',{'passed':True,'vehicle_count':100,'timeline_minutes':1260,'snapshot_minute':600,
        'native_rotation_test':True,'vehicle_click_selected':picked,'soc_matches_existing_table':True,'follow_camera':True,
        'seek_backward_and_endpoints':True,'two_dimensional_editor_preserved':True,'model_and_results_unchanged':True,
        'qml_errors':view.qml_errors,'measured_seek_with_50ms_event_loop_seconds':elapsed,'simulation_reruns':0})
    w.close();app.processEvents();print('3D acceptance passed')


if __name__=='__main__':main()
