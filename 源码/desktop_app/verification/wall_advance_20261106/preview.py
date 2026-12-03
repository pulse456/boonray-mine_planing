import sys,time,json,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np
from PySide6.QtWidgets import QApplication
from view3d import Mine3DView
from core import read,write,ASSETS

here=Path(__file__).resolve().parent
old=read(ASSETS/'render/local_fill_20261106.json');write(here/'baseline_patch.json',old)
patch=copy.deepcopy(old)
patch.update(version='target-circle-with-wall-advance-20261106',replaces_versions=['original-bench-local-display-fill-20261106','target-circle-surrounding-infill-20261106'])
patch['wall_advances']=[{'id':'west-wall-arrow-20261106','polygon_xy_m':[[-420,-170],[-180,60],[200,160],[440,60],[620,-180],[480,-470],[200,-730],[-100,-710],[-450,-460]],
                         'offset_xy_m':[122,-281],'blend_width_m':110,'source':'local displacement following the user-marked wall and arrow; presentation only'}]
write(here/'candidate_patch.json',patch)
app=QApplication([]);v=Mine3DView();v.resize(1200,510);v.quick.setFixedSize(1200,464);v.show()
frame=read(here/'frame.json');c=read(here/'camera.json');R=np.asarray(c['R']);C=np.asarray(c['camera_center']);back=-R[2];pivot=C-back*200
pose=dict(yaw=float(np.degrees(np.arctan2(back[0],back[2]))),pitch=float(-np.degrees(np.arcsin(back[1]))),distance=200,
          panX=float(pivot[0]),panY=float(pivot[1]),panZ=float(pivot[2]),showLabels=False)
write(here/'pose.json',pose)
def events(ms):
    end=time.monotonic()+ms/1000
    while time.monotonic()<end:app.processEvents();time.sleep(.01)
for label,p in [('before',old),('after',patch)]:
    mine=copy.deepcopy(frame['mine']);mine['metadata']['terrain_local_patch']=p
    v.load(mine);v.scene.set_resources(frame['scenario']);v.update_vehicles(frame['records']);root=v.quick.rootObject();root.setProperty('cameraMode','overview')
    for key,value in pose.items():root.setProperty(key,value)
    events(800);v.quick.grabFramebuffer().save(str(here/(label+'.png')))
    write(here/(label+'_stats.json'),v.scene.terrain_stats)
    print(label,json.dumps(v.scene.terrain_stats),flush=True)
v.close();app.quit()
