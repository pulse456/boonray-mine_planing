import sys,time,json,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PySide6.QtWidgets import QApplication
from core import DEFAULT_PROJECTS,read
from ui import MainWindow
from PySide6.QtGui import QVector3D

here=Path(__file__).resolve().parent
app=QApplication(sys.argv)
w=MainWindow();w.open_project(DEFAULT_PROJECTS/'工程验收/三维回放只读验收/project.json')
w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);w.slider.setValue(6000);w.show()
view=w.replay_3d;view.quick.setFixedSize(1441,605)
def wait(ms=600):
    t=time.monotonic()+ms/1000
    while time.monotonic()<t:app.processEvents();time.sleep(.01)
wait()
root=view.quick.rootObject();records=copy.deepcopy(view.scene._vehicles);mine=copy.deepcopy(view.scene.mine)
import numpy as np
c=read(here/'camera_registration.json');R=np.array(c['R']);C=np.array(c['camera_center']).ravel();back=-R[2]
yaw=float(np.degrees(np.arctan2(back[0],back[2])));pitch=float(-np.degrees(np.arcsin(back[1])))
p=C-back*200
for key,value in dict(yaw=yaw,pitch=pitch,distance=200,panX=float(p[0]),panY=float(p[1]),panZ=float(p[2]),showLabels=False).items():root.setProperty(key,value)
root.setProperty('cameraMode','overview');wait()
out=sys.argv[1] if len(sys.argv)>1 else 'before'
if len(sys.argv)>2:
    patch=read(sys.argv[2]);mine['metadata']['terrain_local_patch']=patch
    view.scene.load(mine);w.render_replay();wait(700)
view.quick.grabFramebuffer().save(str(here/(out+'.png')))
print(json.dumps(view.scene.terrain_stats));print('camera',yaw,pitch,p.tolist())
w.close();app.quit()
