import sys,numpy as np
from pathlib import Path
from scipy.interpolate import RegularGridInterpolator
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core import ASSETS,read,write
from terrain_patch import LocalInfill,polygon_membership

here=Path(__file__).resolve().parent;m=read(ASSETS/'research/mine_operations_v12_joint_20261021/mixed/model/mine.json');samples=[]
for r in m['roads']:
    p=np.asarray(r['points_m']);lens=np.linalg.norm(np.diff(p,axis=0),axis=1);cum=np.r_[0,np.cumsum(lens)];L=cum[-1]
    for i,(a,b) in enumerate(zip(p,p[1:])):
        for t in np.linspace(0,1,max(2,int(lens[i]/18)+1)):
            f=(cum[i]+t*lens[i])/L;samples.append([*(a*(1-t)+b*t),r['z_start_m']*(1-f)+r['z_end_m']*f])
samples=np.asarray(samples);s=np.load(here.parent/'target_fill_20261106/registered_fill.npz');xx,yy=np.meshgrid(s['xs'],s['ys']);xy=np.c_[xx.ravel(),yy.ravel()]
old=read(here/'baseline_patch.json');new=read(ASSETS/'render/local_fill_20261106.json')
before=LocalInfill(samples,old).apply(xy,s['before'].ravel(),4)[0]
engine=LocalInfill(samples,new);after,stats=engine.apply(xy,s['before'].ravel(),4)
inside=polygon_membership(xy,new['wall_advances'][0]['polygon_xy_m'])
assert np.array_equal(before[~inside],after[~inside])
pit=xy[:,1]<-900;assert np.array_equal(before[pit],after[pit])
assert (after>=before-1e-8).all()
target=np.array([[-5.5438809+122,-224.5650695-281]])
old_height=engine.wall_surface(target[:,[1,0]])
new_height=engine.apply(target,old_height,4)[0]
source=target-np.array([122,-281]);expected=engine.wall_surface(source[:,[1,0]])
assert np.allclose(new_height,expected)
record={'passed':True,'outside_wall_region_unchanged':True,'main_pit_bottom_unchanged':True,'raise_only':True,
        'arrow_target_profile_matches_translated_wall':True,'display_shift_length_m':float(np.linalg.norm([122,-281])),
        'wall_changed_grid_points':int((after>before+1e-5).sum()),'statistics':stats,'changes_physical_inputs':False,'new_experiments':0}
write(here/'contracts.json',record);print(record)
