import sys,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core import ASSETS,read,write
from terrain_patch import LocalInfill,polygon_membership
from scipy.interpolate import RegularGridInterpolator

here=Path(__file__).resolve().parent;s=np.load(here/'before_grid.npz');old=read(here/'before_patch.json');new=read(ASSETS/'render/local_fill_20261106.json')
xx,yy=np.meshgrid(s['xs'],s['ys']);xy=np.c_[xx.ravel(),yy.ravel()]
before=LocalInfill(s['samples'],old).apply(xy,s['base'].ravel(),4)[0]
after,stats=LocalInfill(s['samples'],new).apply(xy,s['base'].ravel(),4)
inside=polygon_membership(xy,new['cap_fills'][0]['polygon_xy_m'])
assert np.allclose(before[~inside],after[~inside],atol=1e-10,rtol=0)
assert np.all(after>=before-1e-9)
pit=xy[:,1]<-900;assert np.array_equal(before[pit],after[pit])
point=read(here/'mapped_circle.json')['center'][:2]
a=RegularGridInterpolator((s['ys'],s['xs']),before.reshape(xx.shape));b=RegularGridInterpolator((s['ys'],s['xs']),after.reshape(xx.shape))
z0=float(a([[point[1],point[0]]])[0]);z1=float(b([[point[1],point[0]]])[0]);assert z1-z0>15
record={'passed':True,'outside_new_pocket_unchanged':True,'main_pit_bottom_unchanged':True,'raise_only':True,
        'pocket_center_before_m':z0,'pocket_center_after_m':z1,'raised_grid_points':int((after>before+1e-5).sum()),
        'maximum_additional_raise_m':float((after-before).max()),'physical_model_changed':False,'new_experiments':0,'statistics':stats}
write(here/'contracts.json',record);print(record)
