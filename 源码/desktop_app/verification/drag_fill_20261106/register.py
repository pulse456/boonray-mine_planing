import sys,numpy as np,cv2
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PySide6.QtWidgets import QApplication
from core import read,write
from view3d import SceneData,Mesh

here=Path(__file__).resolve().parent;app=QApplication([])
frame=read(here.parent/'wall_advance_20261106/frame.json');Mesh.set_triangles=lambda *args,**kwargs:None
s=SceneData();s.load(frame['mine']);s.update_vehicles(frame['records'])
obs={'T06':[55,98],'T78':[46,126],'T65':[46,152],'T58':[152,106],'T71':[136,129],
     'T02':[311,143],'T18':[207,200],'T83':[462,108],'T34':[409,191],'T33':[466,185],
     'T37':[477,219],'T03':[554,221],'T14':[552,271],'T27':[550,305],'T86':[491,331]}
v={r['id']:r for r in s._vehicles};world=np.array([[v[k]['x'],v[k]['y']+2,v[k]['z']] for k in obs]);screen=np.array(list(obs.values()),float)
K=np.array([[446.,0,476],[0,446.,202.5],[0,0,1.]])
ok,rv,tv,ids=cv2.solvePnPRansac(world,screen,K,None,iterationsCount=3000,reprojectionError=9,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
assert ok and len(ids)>=10
rv,tv=cv2.solvePnPRefineLM(world[ids[:,0]],screen[ids[:,0]],K,None,rv,tv)
R=cv2.Rodrigues(rv)[0];pred=cv2.projectPoints(world,rv,tv,K,None)[0].reshape(-1,2);err=np.linalg.norm(pred-screen,axis=1)
write(here/'camera.json',{'K':K.tolist(),'R':R.tolist(),'camera_center':(-R.T@tv).ravel().tolist(),'scene_center_xy':s.center.tolist(),'zbase':s.zbase,'inliers':len(ids),'median_error_px':float(np.median(err))})
im=cv2.imread('C:/Users/pulse/AppData/Local/Temp/codex-clipboard-73fe9a78-73a6-4496-a9b2-214cf826ae7b.png')
for pt,e in zip(pred,err):cv2.circle(im,tuple(np.rint(pt).astype(int)),4,(0,255,0) if e<9 else (0,0,255),1)
cv2.imwrite(str(here/'registration.png'),im)
print({'inliers':len(ids),'errors':[(k,round(float(e),1)) for k,e in zip(obs,err)]});app.quit()
