import sys,json,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core import read,write,ASSETS
from terrain_patch import LocalInfill
from scipy.interpolate import RegularGridInterpolator
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

here=Path(__file__).resolve().parent
c=read(here/'camera.json');mine=read(here.parent/'wall_advance_20261106/frame.json')['mine'];samples=[]
for r in mine['roads']:
    p=np.asarray(r['points_m']);lens=np.linalg.norm(np.diff(p,axis=0),axis=1);cum=np.r_[0,np.cumsum(lens)];L=cum[-1]
    for i,(a,b) in enumerate(zip(p,p[1:])):
        for t in np.linspace(0,1,max(2,int(lens[i]/18)+1)):
            f=(cum[i]+t*lens[i])/L;samples.append([*(a*(1-t)+b*t),r['z_start_m']*(1-f)+r['z_end_m']*f])
samples=np.asarray(samples);s=np.load(here.parent/'target_fill_20261106/registered_fill.npz')
xs,ys=s['xs'],s['ys'];xx,yy=np.meshgrid(xs,ys);xy=np.c_[xx.ravel(),yy.ravel()]
patch=read(ASSETS/'render/local_fill_20261106.json');write(here/'before_patch.json',patch)
z=LocalInfill(samples,patch).apply(xy,s['before'].ravel(),4)[0].reshape(xx.shape)
np.savez_compressed(here/'before_grid.npz',xs=xs,ys=ys,z=z,base=s['before'],samples=samples)
R=np.array(c['R']);C=np.array(c['camera_center']);K=np.array(c['K']);cx,cy=c['scene_center_xy'];zb=c['zbase']
interp=RegularGridInterpolator((ys,xs),np.floor(z/15)*15,bounds_error=False,fill_value=np.nan)
def hit(u,v):
    direction=R.T@np.linalg.solve(K,[u,v,1.]);t=np.linspace(1,1500,30001);p=C+t[:,None]*direction
    nx=p[:,0]/.1+cx;ny=-p[:,2]/.1+cy;h=interp(np.c_[ny,nx]);delta=p[:,1]-(h-zb)*.22
    ids=np.flatnonzero(np.isfinite(delta)&(delta<=0));i=ids[0]
    return [float(nx[i]),float(ny[i]),float(h[i])]
pixels=[[65,197],[92,173],[126,162],[173,175],[211,197],[242,230],[252,266],[245,300],[204,310],[128,306],[82,282],[65,237]]
polygon=[hit(*p) for p in pixels]
write(here/'mapped_circle.json',{'polygon':polygon,'center':hit(162,247)})
print({'polygon':polygon,'center':hit(162,247)})
fig,ax=plt.subplots(figsize=(9,8));im=ax.pcolormesh(xs,ys,z,cmap='terrain',shading='auto',vmin=0,vmax=260);fig.colorbar(im,ax=ax)
p=np.array(polygon);ax.plot(*np.vstack([p,p[0]])[:,:2].T,'r-',lw=3)
for f in mine['facilities'][:4]:ax.scatter(*f['xy'],c='black');ax.text(*f['xy'],f['id'])
ax.set_xlim(-1000,1800);ax.set_ylim(-1300,600);ax.set_aspect('equal');fig.savefig(here/'circle_native.png',dpi=140)
