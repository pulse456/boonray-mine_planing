"""Check real mouse gestures, including labels, with no simulation reruns."""
import time,traceback,sys
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from core import read,write,sha


def verify_interaction(w,app,target):
    before={str(p):sha(p) for p in w.project.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    def events(ms=250):
        end=time.monotonic()+ms/1000
        while time.monotonic()<end:app.processEvents();time.sleep(.01)
    def drag(widget,start,delta,button=Qt.MouseButton.LeftButton):
        QTest.mousePress(widget,button,pos=start)
        for i in range(1,7):QTest.mouseMove(widget,start+QPoint(delta.x()*i//6,delta.y()*i//6),20);events(35)
        QTest.mouseRelease(widget,button,pos=start+delta);events()
    def shot(name,widget=None):
        events();(widget or w).grab().save(str(target.parent/(name+'.png')))
    try:
        target.parent.mkdir(parents=True,exist_ok=True)
        w.tabs.setCurrentIndex(0);events();w.map.fit();events()
        center=w.map.mapToScene(w.map.viewport().rect().center())
        drag(w.map.viewport(),QPoint(200,180),QPoint(100,60))
        moved=w.map.mapToScene(w.map.viewport().rect().center());assert (moved-center).manhattanLength()>10
        w.map.fit();shot('overview');shot('route',w.tabs)
        w.tabs.setCurrentIndex(1);shot('scenario',w.tabs)
        w.tabs.setCurrentIndex(2);shot('results',w.tabs)
        w.tabs.setCurrentIndex(4);w.editor.forms.setCurrentIndex(2);shot('editor_window')
        w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.slider.setValue(6000);events()
        v=w.replay_3d;v.camera('repair');events();root=v.quick.rootObject();v.nav_mode.setCurrentIndex(0)
        original=(root.property('panX'),root.property('panZ'))
        drag(v.quick,QPoint(380,210),QPoint(65,30))
        assert original!=(root.property('panX'),root.property('panZ'))
        v.nav_mode.setCurrentIndex(1);yaw=root.property('yaw');drag(v.quick,QPoint(380,210),QPoint(60,20));assert root.property('yaw')!=yaw
        original=(root.property('panX'),root.property('panZ'));drag(v.quick,QPoint(380,210),QPoint(-55,22),Qt.MouseButton.RightButton)
        assert original!=(root.property('panX'),root.property('panZ'))
        original=(root.property('panX'),root.property('panZ'));drag(v.quick,QPoint(380,210),QPoint(45,-20),Qt.MouseButton.MiddleButton)
        assert original!=(root.property('panX'),root.property('panZ'))
        v.camera('repair');v.nav_mode.setCurrentIndex(0);events()
        layout=root.property('labelLayout');layout=layout.toVariant() if hasattr(layout,'toVariant') else layout
        labels=[(tid,p) for tid,p in layout.items() if p.get('shown') and 45<p['sx']<v.quick.width()-60 and 110<p['sy']<v.quick.height()-45]
        assert labels
        tid,p=labels[0];start=QPoint(int(p['sx']),int(p['sy']-12));original=(root.property('panX'),root.property('panZ'))
        drag(v.quick,start,QPoint(55,25));assert original!=(root.property('panX'),root.property('panZ'))
        v.camera('repair');events();point=root.vehicleScreen(tid)
        QTest.mouseClick(v.quick,Qt.MouseButton.LeftButton,pos=QPoint(int(point.x()),int(point.y()-12)));events();assert v.scene._selected==tid
        v.camera('follow');events();drag(v.quick,QPoint(380,210),QPoint(50,20));assert root.property('cameraMode')!='follow' and root.property('distance')<=45
        v.camera('repair');v.nav_mode.setCurrentIndex(0);events();shot('replay',w.tabs)
        root.setProperty('showLabels',False);events();v.quick.grabFramebuffer().save(str(target.parent/'filled_pocket.png'))
        assert all(sha(p)==h for p,h in before.items())
        write(target,{'passed':True,'packaged':bool(getattr(sys,'frozen',False)),
              'two_dimensional_fit_view_drag':True,'three_dimensional_left_pan':True,'rotation_mode':True,
              'right_and_middle_pan':True,'drag_started_on_vehicle_label':True,'label_click_selection':True,
              'follow_mode_drag_exits_cleanly':True,'qml_errors':v.qml_errors,'project_files_unchanged':True,
              'terrain_display':v.scene.terrain_stats,'new_simulations':0,
              'button_labels':sorted({b.text() for b in w.findChildren(QPushButton) if b.text()})})
        w.close();app.quit()
    except Exception:
        write(target,{'passed':False,'error':traceback.format_exc()});w.close();app.exit(2)
