import sys,time,copy,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core import read,write
from PySide6.QtWidgets import QApplication
from view3d import Mine3DView

here=Path(__file__).resolve().parent;app=QApplication([]);v=Mine3DView();v.quick.setFixedSize(1200,510);v.show()
frame=read(here.parent/'wall_advance_20261106/frame.json');c=read(here/'camera.json');R=np.array(c['R']);C=np.array(c['camera_center']);back=-R[2];pivot=C-back*200
pose={'yaw':float(np.degrees(np.arctan2(back[0],back[2]))),'pitch':float(-np.degrees(np.arcsin(back[1]))),'distance':200,
      'panX':float(pivot[0]),'panY':float(pivot[1]),'panZ':float(pivot[2]),'showLabels':False}
write(here/'pose.json',pose)
for label,file in [('before','before_patch.json'),('after','candidate_patch.json')]:
    mine=copy.deepcopy(frame['mine']);mine['metadata']['terrain_local_patch']=read(here/file)
    v.load(mine);v.scene.set_resources(frame['scenario']);v.update_vehicles(frame['records']);root=v.quick.rootObject();root.setProperty('cameraMode','overview')
    for key,value in pose.items():root.setProperty(key,value)
    end=time.monotonic()+.8
    while time.monotonic()<end:app.processEvents();time.sleep(.01)
    v.quick.grabFramebuffer().save(str(here/(label+'.png')));write(here/(label+'_stats.json'),v.scene.terrain_stats)
    print(label,v.scene.terrain_stats,flush=True)
v.close();app.quit()
