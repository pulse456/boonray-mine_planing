"""Read-only native close-up acceptance, on recorded positions and existing replay."""
import time,traceback,sys,hashlib
import numpy as np
from core import write,sha

def verify_closeups(w,app,target):
    before={str(p):sha(p) for p in w.project.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    target.parent.mkdir(parents=True,exist_ok=True)
    notes={}
    def events(ms=400):
        end=time.monotonic()+ms/1000
        while time.monotonic()<end:app.processEvents();time.sleep(.012)
    def shoot(name):
        events(650);root.updateLabels();events(150)
        v.quick.grabFramebuffer().save(str(target.parent/(name+'.png')))
        notes[name]={'distance':root.property('distance'),'yaw':root.property('yaw'),'pitch':root.property('pitch')}
    def focus(f,distance,yaw):
        root.setProperty('cameraMode','overview')
        for key,value in dict(panX=f['x'],panY=f['y']+.8,panZ=f['z'],yaw=yaw,pitch=-22,distance=distance).items():root.setProperty(key,value)
    try:
        w.resize(1560,1020);w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.slider.setValue(6000)
        w.toggle_3d_focus();events(600);v=w.replay_3d;root=v.quick.rootObject()
        assert root and not v.qml_errors, str(v.qml_errors)
        from PySide6.QtCore import QTimer,Qt
        from PySide6.QtWidgets import QInputDialog, QComboBox
        def select_device(label):
            def choose():
                picker=next((child for child in v.findChildren(QInputDialog) if child.isVisible()),None)
                if picker is None:return
                selector=picker.findChild(QComboBox)
                selector.setCurrentIndex(selector.findText(label))
                picker.accept()
            QTimer.singleShot(100,choose)
            v.find_device.click()
            events(150)
        root.setProperty('showLabels',False)
        f=next(f for f in v.scene._fac if 'shovel' in f['kind']);v.scene.selectFacility(f['id'])
        focus(f,6.5,f['heading']-38);shoot('shovel_context')
        if hasattr(v,'inspect'):v.inspect.setChecked(True)
        shoot('shovel_close');notes['shovel_close']['facility']=f['id']
        f=next(f for f in v.scene._fac if f['kind']=='swap_station')
        select_device(f'{f["id"]} · {f["label"]}')
        assert v.scene._selected_facility['id']==f['id'] and root.property('cameraMode')=='facility'
        shoot('station_close');notes['station_close']['facility']=f['id']
        for key,value in dict(pitch=-8,panY=f['y']+.5,distance=6.5).items():root.setProperty(key,value)
        shoot('station_interior')
        moving=[t for t in v.scene._vehicles if t.get('state') in {'to_loader','loaded_haul','to_swap','returning'}]
        def separation(t):
            return min(((t['x']-other['x'])**2+(t['z']-other['z'])**2 for other in v.scene._vehicles if t['id']!=other['id']),default=10000)
        truck=max(moving or v.scene._vehicles,key=separation)
        select_device(f'{truck["id"]} · 矿卡')
        assert v.scene._selected==truck['id'] and root.property('cameraMode')=='follow'
        for key,value in dict(yaw=truck['heading']-38,pitch=-18,distance=5.5).items():root.setProperty(key,value)
        shoot('truck_close');notes['truck_close'].update(vehicle=truck['id'],state=truck['state'],soc=truck['soc'],nearest_distance_scene_units=separation(truck)**.5)
        root.setProperty('cameraMode','overview');focus(truck,10,truck['heading']+80);root.setProperty('pitch',-43);shoot('road_close')
        if hasattr(v,'inspect'):v.inspect.setChecked(False)
        root.setProperty('showLabels',True);v.camera('pit');shoot('mine')
        # Prove timeline and navigation remain responsive; benchmark only this PC.
        count=24;start=time.monotonic()
        for i in range(count):
            root.setProperty('yaw',root.property('yaw')+.6);app.processEvents();v.quick.grabFramebuffer()
        frame_rate=count/max(.001,time.monotonic()-start)
        rendered=[]
        def on_frame():rendered.append(time.monotonic())
        win=v.quick.quickWindow();win.afterRendering.connect(on_frame,Qt.ConnectionType.DirectConnection)
        timer=QTimer();timer.setInterval(20);timer.timeout.connect(lambda:root.setProperty('yaw',root.property('yaw')+.15));timer.start()
        end=time.monotonic()+3
        while time.monotonic()<end:app.processEvents();time.sleep(.002)
        timer.stop();win.afterRendering.disconnect(on_frame)
        live_fps=(len(rendered)-1)/max(.001,rendered[-1]-rendered[0]) if len(rendered)>1 else None
        w.slider.setValue(6020);events();assert abs(w.slider.value()-6020)<1
        w.slider.setValue(6000);events()
        root.setProperty('highQuality',False);events();assert root.property('highQuality') is False
        root.setProperty('highQuality',True);events()
        for p,h in before.items():assert sha(p)==h
        def ph(mesh):
            a=np.frombuffer(bytes(mesh.vertexData()),np.float32).reshape(-1,mesh.stride()//4)
            return hashlib.sha256(np.ascontiguousarray(a[:,:3]).tobytes()).hexdigest()
        assert not v.qml_errors
        w.toggle_3d_focus();events();w.grab().save(str(target.parent/'gui.png'))
        library=getattr(v,'equipment',None)
        result=dict(passed=True,packaged=bool(getattr(sys,'frozen',False)),views=notes,qml_errors=v.qml_errors,
            protected_project_unchanged=True,new_simulations=0,vehicles=len(v.scene._vehicles),
            terrain_positions_sha256=ph(v.scene.terrain),road_positions_sha256=ph(v.scene.roads),
            timeline_verified=True,quality_switch_verified=True,device_search_verified=True,render_capture_fps_local=round(frame_rate,2),
            live_rotation_fps_local=round(live_fps,2) if live_fps else None,live_rotation_frame_count=len(rendered),
            render_measurement='24 synchronous framebuffer captures while rotating; local QA, not a cross-machine FPS guarantee',
            equipment_meshes=getattr(library,'stats',{}),closeup_inspection_enabled=hasattr(v,'inspect'),
            inspection_explanation='Close-ups use the selectable equipment-inspection visibility filter; context and mine views retain the full replay')
        write(target,result);w.close();app.quit()
    except Exception:
        write(target,dict(passed=False,error=traceback.format_exc()));w.close();app.exit(2)
