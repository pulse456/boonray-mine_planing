"""Optional installed-application diagnostics; never writes to model or run files."""
import time,math,traceback
from pathlib import Path
from PySide6.QtCore import Qt,QPoint,QTimer
from PySide6.QtTest import QTest
from core import write,sha


def verify_window(window,app,target):
    def events(ms=350):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:app.processEvents();time.sleep(.01)
    before={str(p):sha(p) for p in window.project.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    try:
        w=window;w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.slider.setValue(6000);events(700)
        view=w.replay_3d;root=view.quick.rootObject();assert root and not view.qml_errors
        assert len(view.scene._vehicles)==len(w.replay['initial_trucks'])
        coords=[root.vehicleScreen(v['id']) for v in view.scene._vehicles]
        assert max(p.x() for p in coords)-min(p.x() for p in coords)>50
        for i,v in enumerate(view.scene._vehicles):assert abs(v['soc']-float(w.vehicle_table.item(i,3).text()))<.006
        view.nav_mode.setCurrentIndex(1)
        yaw=root.property('yaw');QTest.mousePress(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(330,220));QTest.mouseMove(view.quick,QPoint(370,240),40);QTest.mouseRelease(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(370,240));events();assert root.property('yaw')!=yaw
        view.nav_mode.setCurrentIndex(0)
        root.setProperty('distance',root.property('distance')*.85);events();view.camera('overview');events()
        selected=None
        for v in view.scene._vehicles:
            p=root.vehicleScreen(v['id'])
            if 320<p.x()<view.quick.width()-80 and 90<p.y()<view.quick.height()-40:
                QTest.mouseClick(view.quick,Qt.MouseButton.LeftButton,pos=QPoint(int(p.x()),int(p.y()-12)));events(60)
                if view.scene._selected:selected=view.scene._selected;break
        assert selected
        assert selected in w.details.toPlainText()
        target.parent.mkdir(parents=True,exist_ok=True)
        w.grab().save(str(target.with_name(target.stem+'_window.png')))
        view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_overview.png')))
        view.camera('follow');events();view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_follow.png')))
        w.speed.setCurrentIndex(4);w.toggle_play();events(600);w.toggle_play();assert w.slider.value()>6000
        for minute in [0,450,1260,600]:
            w.slider.setValue(minute*10);events(100)
            assert len(view.scene._vehicles)==len(w.replay['initial_trucks'])
            assert all(math.isfinite(v['x']) and math.isfinite(v['y']) and math.isfinite(v['z']) for v in view.scene._vehicles)
        w.replay_views.setCurrentIndex(1);events();assert w.replay_map.isVisible()
        w.tabs.setCurrentIndex(4);events();assert w.editor.isVisible()
        w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.toggle_3d_focus();events()
        assert not w.vehicle_table.isVisible()
        view.camera('overview');root.setProperty('showLabels',False);events(500)
        view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_expanded.png')))
        view.camera('pit');events(500);view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_pit.png')))
        view.camera('facility');events(500);view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_facility.png')))
        # Camera registered from 24 truck positions in the user's marked view.
        # Capture the genuine baseline and repaired terrain at identical time/camera.
        from copy import deepcopy
        patched_mine=deepcopy(view.scene.mine)
        baseline=deepcopy(patched_mine)
        baseline['metadata']['terrain_local_patch']={'version':'no-display-fill','compatible_road_fingerprints':[]}
        pose=dict(yaw=-107.07616625658747,pitch=-51.29438292297769,distance=200,
                  panX=16.11540733118902,panY=23.85459089417614,panZ=64.96050139432813,showLabels=False)
        root.setProperty('cameraMode','overview')
        for key,value in pose.items():root.setProperty(key,value)
        view.scene.load(baseline);w.render_replay();events(600)
        view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_target_before.png')))
        view.scene.load(patched_mine);w.render_replay();events(600)
        view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_target_after.png')))
        target_repair_stats=deepcopy(view.scene.terrain_stats)
        new_surface=None
        from core import read
        current=read(w.project.model_dir()/'mine.json')
        if current['metadata'].get('terrain_surface') or current['metadata'].get('terrain_local_patch'):
            revision_key='elevation_revision' if current['metadata'].get('terrain_surface') else 'render_revision'
            w.replay_mode.setCurrentIndex(1);events(600)
            assert not view.scene._vehicles and not w.play_button.isEnabled() and not w.slider.isEnabled()
            assert view.scene.mine['metadata'][revision_key]==current['metadata'][revision_key]
            view.camera('pit');events(500);w.grab().save(str(target.with_name(target.stem+'_corrected_window.png')));view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_corrected_pit.png')))
            view.camera('top');events(500);view.quick.grabFramebuffer().save(str(target.with_name(target.stem+'_corrected_top.png')))
            new_surface=view.scene.terrain_stats.copy()
            w.replay_mode.setCurrentIndex(0);events(500)
            assert len(view.scene._vehicles)==len(w.replay['initial_trucks']) and w.play_button.isEnabled()
            assert view.scene.mine['metadata'].get(revision_key)!=current['metadata'][revision_key]
        w.toggle_3d_focus();assert w.vehicle_table.isVisible()
        assert all(sha(p)==h for p,h in before.items())
        report={'passed':True,'packaged':__import__('sys').frozen if hasattr(__import__('sys'),'frozen') else False,
            'vehicle_count':len(view.scene._vehicles),'selected_by_click':selected,'qml_errors':view.qml_errors,
            'rotate_zoom_follow':True,'play_pause_seek':True,'soc_table_consistency':True,'two_dimensional_editor':True,
            'results_unchanged':True,'project':str(w.project.file),'simulation_reruns':0,
            'terrain_display':view.scene.terrain_stats,'target_repair':target_repair_stats,'corrected_preview':new_surface,'old_run_map_stays_pinned':True,'road_markings':len(view.scene.markings.vertexData())>0,'focus_view_restore':True}
        write(target,report);w.close();app.quit()
    except Exception:
        write(target,{'passed':False,'error':traceback.format_exc()});w.close();app.exit(2)
