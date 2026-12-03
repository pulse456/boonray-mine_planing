"""Owned-app checks and screenshots for the user manual, without new simulations."""
import sys,time,traceback
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton,QDockWidget,QLabel
from core import read,write,sha,ASSETS


def verify_update(w,app,target):
    def events(ms=250):
        stop=time.monotonic()+ms/1000
        while time.monotonic()<stop:app.processEvents();time.sleep(.01)
    def finish_job(timeout=180):
        stop=time.monotonic()+timeout
        while w.process is not None and time.monotonic()<stop:events(100)
        assert w.process is None,'功能检查超时'
    def shot(name,widget=None):
        events(350);(widget or w).grab().save(str(target.parent/(name+'.png')))
    try:
        target.parent.mkdir(parents=True,exist_ok=True)
        assert not w.tabs.tabBar().isVisible()
        navigation=[];root=w.tree.topLevelItem(0)
        for i in range(5):
            item=root.child(i);w.tree_clicked(item,0);events(80)
            assert w.tabs.currentIndex()==i;navigation.append(item.text(0))
        # Reproduce the screenshot's map check in a separate QA project.
        w.editor.forms.setCurrentIndex(2)
        ix=w.editor.facilities.findData('FAC_004')
        if ix>=0:w.editor.facilities.setCurrentIndex(ix)
        w.editor.check();finish_job()
        text=w.log.toPlainText()
        assert '检查道路连接、设施接入与参数迁移' in text,text
        assert '\ufffd' not in text,text
        scroll=w.editor.forms.currentWidget();assert scroll.horizontalScrollBar().maximum()==0
        shot('editor_window');shot('editor_facilities',w.editor.forms)
        w.editor.forms.setCurrentIndex(0);shot('editor_nodes',w.editor.forms)
        w.editor.forms.setCurrentIndex(1);shot('editor_roads',w.editor.forms)
        w.editor.forms.setCurrentIndex(2)
        w.tabs.setCurrentIndex(0);w.query_route();finish_job();shot('route',w.tabs);shot('overview')
        w.tabs.setCurrentIndex(1);shot('scenario',w.tabs)
        w.tabs.setCurrentIndex(2);shot('results',w.tabs)
        w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.slider.setValue(6000)
        w.replay_3d.camera('repair');events(500);shot('replay',w.tabs)
        assert len(w.replay_3d.scene._vehicles)==100
        assert w.replay_3d.scene.terrain_stats['display_patch_version']=='target-circle-with-wall-advance-20261106'
        assert w.replay_3d.scene.terrain_stats['local_fill'].get('wall_advances')
        w.replay_3d.quick.rootObject().setProperty('showLabels',False);events(250)
        w.replay_3d.quick.grabFramebuffer().save(str(target.parent/'wall_after.png'))
        w.replay_3d.scene.selectVehicle('T11');events(150);shot('vehicle_details',w.details)
        w.replay_mode.setCurrentIndex(1);events(400)
        assert not w.replay_3d.scene._vehicles and not w.slider.isEnabled()
        shot('current_map',w.tabs)
        w.replay_mode.setCurrentIndex(0);events(400)
        assert len(w.replay_3d.scene._vehicles)==100
        # Inspect export from the saved result; neither simulation nor pricing reruns.
        w.export_to(target.parent/'sample_report')
        docks=w.findChildren(QDockWidget);docks[0].hide();w.restore_window_layout();events(150)
        assert all(d.isVisible() for d in docks)
        labels=sorted({b.text() for b in w.findChildren(QPushButton) if b.text()})
        write(target,{'passed':True,'packaged':bool(getattr(sys,'frozen',False)),
              'chinese_worker_output':True,'utf8_log_text':text,'main_tab_bar_hidden':True,'left_navigation_pages':navigation,
              'editor_labels_not_clipped':True,'layout_restoration':True,'current_map_and_historical_replay':True,
              'route_query_and_export':True,'button_labels':labels,'terrain_display':w.replay_3d.scene.terrain_stats,
              'new_simulations':0,'project':str(w.project.file)})
        w.close();app.quit()
    except Exception:
        write(target,{'passed':False,'error':traceback.format_exc()});w.close();app.exit(2)
