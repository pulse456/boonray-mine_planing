import sys,json,gzip,math
from pathlib import Path
from bisect import bisect_right
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np,cv2
from PySide6.QtWidgets import QApplication
from core import Project,DEFAULT_PROJECTS,read,write
from view3d import SceneData,Mesh

here=Path(__file__).resolve().parent
app=QApplication([])
p=Project(DEFAULT_PROJECTS/'工程验收/三维回放只读验收/project.json')
r=p.results()[0];mine=read(p.model_dir(r.get('mine_revision',0))/'mine.json')
with gzip.open(p.root/r['replay_file'],'rt',encoding='utf8') as f:d=json.load(f)
log=d.get('log',d);by={}
for t in log['trace_segments']:
    if 'path_catalog_ref' in t:t.update(d['catalog'][t['path_catalog_ref']])
    by.setdefault(str(t['truck_id']),[]).append(t)
fac={f['id']:f for f in mine['facilities']};records=[]
for tid,initial in log['initial_trucks'].items():
    traces=sorted(by.get(tid,[]),key=lambda t:(t['start'],t['end']));soc=initial['soc_pct']
    for t in traces:
        t['_soc_start']=soc;soc=100. if t['state']=='swapping' else soc-(t.get('realized_soc_delta_pct',0) or 0)
    ix=bisect_right([t['start'] for t in traces],600)-1;t=traces[ix] if ix>=0 else None
    heading=0
    if t is None:point=fac[initial['location_id']]['lonlat'];soc=initial['soc_pct'];state='待派';location=initial['location_id']
    else:
        fraction=max(0,min(1,(600-t['start'])/max(1e-9,t['end']-t['start'])))
        pts=t.get('points',[]);state=t['state'];location=t.get('to','')
        if pts:
            lens=[math.hypot((b[0]-a[0])*math.cos(math.radians(a[1])),b[1]-a[1]) for a,b in zip(pts,pts[1:])]
            target=sum(lens)*fraction;point=pts[-1]
            for a,b,L in zip(pts,pts[1:],lens):
                if target<=L and L>0:
                    f=target/L;point=[a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1])]
                    heading=math.degrees(math.atan2((b[0]-a[0])*math.cos(math.radians(a[1])),-(b[1]-a[1])));break
                target-=L
        else:point=fac.get(t.get('from'),fac[initial['location_id']])['lonlat']
        soc=t['_soc_start']-fraction*(t.get('realized_soc_delta_pct',0) or 0)
        if state=='swapping' and fraction>=1:soc=100.
        if 600>=t['end']:state='已返场' if t['state']=='returning' else '待下一事件'
    records.append(dict(id=tid,point=point,heading=heading,soc=soc,state=state,stateLabel=state,task='回放任务',location=location,
                        loaded=bool(t and t['state'] in {'loaded_haul','unloading','queue_dump','dumping','queue_unload'}),material=(t or {}).get('material',''),_trace=t))
# No meshes are needed for registration, only the exact production projection.
Mesh.set_triangles=lambda *args,**kw:None
scene=SceneData();scene.load(mine);scene.update_vehicles(records)
write(here/'frame.json',{'vehicles':scene._vehicles,'records':records,'scenario':log.get('scenario',{}),'mine':mine})
observations={'T11':[296,230],'T19':[265,265],'T18':[332,99],'T02':[405,105],'T90':[484,109],
              'T51':[587,85],'T16':[595,114],'T10':[538,129],'T37':[468,203],'T03':[523,243],
              'T86':[415,272],'T14':[484,269],'T27':[470,286],'T22':[65,89],'T53':[451,165]}
vehicles={v['id']:v for v in scene._vehicles}
world=np.array([[vehicles[k]['x'],vehicles[k]['y']+2,vehicles[k]['z']] for k in observations],float)
screen=np.array(list(observations.values()),float)
K=np.array([[409.9,0,472],[0,409.9,182.5],[0,0,1.]])
ok,rv,tv,inliers=cv2.solvePnPRansac(world,screen,K,None,iterationsCount=3000,reprojectionError=8,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
assert ok and len(inliers)>=10
rv,tv=cv2.solvePnPRefineLM(world[inliers[:,0]],screen[inliers[:,0]],K,None,rv,tv)
R=cv2.Rodrigues(rv)[0];pred=cv2.projectPoints(world,rv,tv,K,None)[0].reshape(-1,2);errors=np.linalg.norm(pred-screen,axis=1)
write(here/'camera.json',{'K':K.tolist(),'R':R.tolist(),'t':tv.tolist(),'camera_center':(-R.T@tv).ravel().tolist(),
                        'scene_center_xy':scene.center.tolist(),'zbase':scene.zbase,'inliers':len(inliers),'median_error_px':float(np.median(errors))})
im=cv2.imread('C:/Users/pulse/AppData/Local/Temp/codex-clipboard-f6532a15-356e-44b8-9b8f-479c75208440.png')
for i,(q,k) in enumerate(zip(pred,observations)):
    cv2.circle(im,tuple(np.rint(q).astype(int)),4,(0,255,0) if errors[i]<8 else (0,0,255),1)
cv2.imwrite(str(here/'registration.png'),im)
print(json.dumps({'inliers':len(inliers),'errors':[(k,round(float(e),1)) for k,e in zip(observations,errors)]}));app.quit()
