from pathlib import Path
import json,numpy as np
from scipy.interpolate import RegularGridInterpolator
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

here=Path(__file__).resolve().parent;c=json.loads((here/'camera.json').read_text());s=np.load(here.parent/'target_fill_20261106/registered_fill.npz')
R=np.array(c['R']);C=np.array(c['camera_center']);K=np.array(c['K']);cx,cy=c['scene_center_xy'];zb=c['zbase']
xs,ys=s['xs'],s['ys'];z=s['after'];interp=RegularGridInterpolator((ys,xs),np.floor(z/15)*15,bounds_error=False,fill_value=np.nan)
def hit(u,v,level=None):
    d=R.T@np.linalg.solve(K,[u,v,1.])
    if level is not None:
        t=((level-zb)*.22-C[1])/d[1];p=C+t*d
        return [float(p[0]/.1+cx),float(-p[2]/.1+cy),level]
    t=np.linspace(1,1500,30001);p=C+t[:,None]*d
    nx=p[:,0]/.1+cx;ny=-p[:,2]/.1+cy;h=interp(np.c_[ny,nx]);delta=p[:,1]-(h-zb)*.22
    ids=np.flatnonzero(np.isfinite(delta)&(delta<=0));i=ids[0]
    return [float(nx[i]),float(ny[i]),float(h[i])]
screen=[[144,208],[153,173],[191,143],[230,119],[253,133],[255,162],[234,192],[223,220],[184,236],[150,233]]
polygon=[hit(*p) for p in screen];start=hit(209,188);end=hit(258,204,start[2]);actual=hit(258,204)
print(json.dumps({'polygon':polygon,'arrow_start':start,'arrow_tip_same_elevation':end,'arrow_tip_ground':actual}))
(here/'mapped_target.json').write_text(json.dumps({'polygon':polygon,'arrow_start':start,'arrow_tip_same_elevation':end,'arrow_tip_ground':actual},indent=2))
fig,ax=plt.subplots(figsize=(9,8));im=ax.pcolormesh(xs,ys,z,cmap='terrain',shading='auto',vmin=0,vmax=260);fig.colorbar(im,ax=ax)
p=np.array(polygon);ax.plot(*np.vstack([p,p[0]])[:,:2].T,'r-',lw=3)
old=json.loads((here.parents[1]/'assets/render/local_fill_20261106.json').read_text());op=np.array(old['polygon_xy_m']);ax.plot(*np.vstack([op,op[0]]).T,'c--')
ax.annotate('',xy=end[:2],xytext=start[:2],arrowprops={'arrowstyle':'->','color':'red','lw':3})
ax.set_aspect('equal');fig.savefig(here/'target_native.png',dpi=130)
