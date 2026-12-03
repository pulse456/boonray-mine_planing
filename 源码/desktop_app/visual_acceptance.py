"""Capture native renderer views and protect model/replay bytes. No simulation."""
import hashlib,time,traceback,sys
from pathlib import Path
import numpy as np
from core import read,write,sha,ASSETS

def verify_visual(w,app,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    before={str(p):sha(p) for p in w.project.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    def events(ms=450):
        end=time.monotonic()+ms/1000
        while time.monotonic()<end:app.processEvents();time.sleep(.012)
    diagnostics={}
    def capture(name):
        events(650);root.updateLabels();events(200)
        from PySide6.QtCore import QObject
        objects=root.findChildren(QObject)
        diagnostics[name]=dict(detailed_objects=[o.objectName() for o in objects if o.objectName().startswith(('truck_','facility_')) and o.property('detailed')],
                               camera_distance=root.property('distance'))
        v.quick.grabFramebuffer().save(str(target.parent/(name+'.png')))
    try:
        w.resize(1560,1020);w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0)
        w.slider.setValue(6000);w.toggle_3d_focus();events(650)
        v=w.replay_3d;root=v.quick.rootObject();assert root and not v.qml_errors
        root.setProperty('showLabels',False);v.camera('pit');capture('pit')
        root.setProperty('dayMode',False);capture('night');root.setProperty('dayMode',True)
        v.camera('repair');capture('repair')
        v.camera('overview');capture('overview')
        f=next(f for f in v.scene._fac if f['kind']=='swap_station')
        v.scene.selectFacility(f['id']);root.setProperty('cameraMode','overview')
        for key,value in dict(panX=f['x'],panY=f['y']+1,panZ=f['z'],yaw=-32,pitch=-30,distance=22).items():root.setProperty(key,value)
        capture('station')
        f=next(f for f in v.scene._fac if 'shovel' in f['kind']);v.scene.selectFacility(f['id'])
        for key,value in dict(panX=f['x'],panY=f['y']+1,panZ=f['z'],yaw=-42,pitch=-25,distance=19).items():root.setProperty(key,value)
        capture('shovel')
        truck=next(t for t in v.scene._vehicles if t.get('loaded'))
        v.scene.selectVehicle(truck['id']);v.camera('follow')
        for key,value in dict(yaw=-32,pitch=-23,distance=13).items():root.setProperty(key,value)
        capture('truck')
        assert diagnostics['station']['detailed_objects'] and diagnostics['shovel']['detailed_objects']
        assert any(name.startswith('truck_') for name in diagnostics['truck']['detailed_objects'])
        root.setProperty('showLabels',True);v.camera('pit');capture('annotated')
        w.toggle_3d_focus();events();w.grab().save(str(target.parent/'window.png'))
        def position_hash(mesh):
            data=np.frombuffer(bytes(mesh.vertexData()),np.float32).reshape(-1,mesh.stride()//4)
            return hashlib.sha256(np.ascontiguousarray(data[:,:3]).tobytes()).hexdigest()
        assert all(sha(p)==h for p,h in before.items())
        checks=dict(passed=True,packaged=bool(getattr(sys,'frozen',False)),qml_errors=v.qml_errors,
                    project_files_unchanged=True,new_simulations=0,vehicles=len(v.scene._vehicles),
                    terrain_positions_sha256=position_hash(v.scene.terrain),road_positions_sha256=position_hash(v.scene.roads),
                    model_sha256=sha(w.project.model_dir()/'mine.json'),query_sha256=sha(w.project.model_dir()/'query_joint_shrinkage_100.json'),
                    display_patch_sha256=sha(ASSETS/'render/local_fill_20261106.json'),terrain_stats=v.scene.terrain_stats,views=diagnostics)
        if hasattr(v,'quality'):
            v.quality.setCurrentIndex(1);events();assert root.property('highQuality') is False
            v.quality.setCurrentIndex(0);events();assert root.property('highQuality') is True
            checks['quality_switch']=True
        v.road_lines.setChecked(True);events();assert root.property('showRoadLines') is True
        v.road_lines.setChecked(False);checks['road_markings_switch']=True
        assert not v.qml_errors
        write(target,checks);w.close();app.quit()
    except Exception:
        write(target,dict(passed=False,error=traceback.format_exc()));w.close();app.exit(2)
