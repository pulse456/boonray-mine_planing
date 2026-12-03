import json
from pathlib import Path
import numpy as np
from scipy.interpolate import RegularGridInterpolator
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

here=Path(__file__).resolve().parent
c=json.loads((here/'camera_registration.json').read_text())
s=np.load(here.parent/'local_fill_20261106/diagnosis.npz')
print('arrays',s.files)
xs,ys=s['xs'],s['ys'];zz=s['original'] if 'original' in s else s['base'] if 'base' in s else s['z']
R=np.array(c['R']);C=np.array(c['camera_center']).ravel();K=np.array(c['K']);cx,cy=c['scene_center_xy'];zb=c['zbase']
interp=RegularGridInterpolator((ys,xs),np.floor(zz/15)*15,bounds_error=False,fill_value=np.nan)
def hit(u,v):
    d=R.T@np.linalg.solve(K,[u,v,1.])
    ts=np.linspace(1,1500,30001);p=C+ts[:,None]*d
    nx=p[:,0]/.1+cx;ny=-p[:,2]/.1+cy
    heights=interp(np.c_[ny,nx]);deltas=p[:,1]-(heights-zb)*.22
    ix=np.flatnonzero(np.isfinite(deltas)&(deltas<=0))
    if not len(ix):return None
    i=ix[0];return [float(nx[i]),float(ny[i]),float(heights[i])]
screen=[[130,290],[120,380],[200,460],[300,492],[430,475],[510,410],[520,325],[470,252],[370,220],[230,195],[165,230]]
poly=[hit(*p) for p in screen]
print('polygon',poly,'center',hit(325,345))
(here/'mapped_circle.json').write_text(json.dumps({'screen':screen,'native_polygon':poly,'center':hit(325,345)},indent=2))
fig,ax=plt.subplots(figsize=(10,9));im=ax.pcolormesh(xs,ys,zz,cmap='terrain',vmin=0,vmax=260,shading='auto');fig.colorbar(im,ax=ax)
p=np.array(poly);ax.plot(*np.vstack([p,p[0]])[:,:2].T,'r-',lw=3)
ax.scatter([1041,773,-19,937],[-514,-163,-828,-883],c='black')
for i,xy in enumerate([[1041,-514],[773,-163],[-19,-828],[937,-883]]):ax.text(*xy,str(i+1))
ax.set_aspect('equal');fig.savefig(here/'target_native.png',dpi=140)
