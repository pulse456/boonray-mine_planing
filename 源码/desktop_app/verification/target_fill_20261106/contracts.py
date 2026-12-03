import sys,json,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter
from terrain_patch import LocalInfill,polygon_membership,road_fingerprint
from core import read,write,ASSETS,sha

here=Path(__file__).resolve().parent
m=read(ASSETS/'research/mine_operations_v12_joint_20261021/mixed/model/mine.json')
patch=read(ASSETS/'render/local_fill_20261106.json')
assert road_fingerprint(m) in patch['compatible_road_fingerprints']
samples=[]
for r in m['roads']:
    p=np.asarray(r['points_m']);lens=np.linalg.norm(np.diff(p,axis=0),axis=1);cum=np.r_[0,np.cumsum(lens)];length=cum[-1]
    for i,(a,b) in enumerate(zip(p,p[1:])):
        for t in np.linspace(0,1,max(2,int(lens[i]/18)+1)):
            f=(cum[i]+t*lens[i])/length;samples.append([*(a*(1-t)+b*t),r['z_start_m']*(1-f)+r['z_end_m']*f])
samples=np.asarray(samples);tree=cKDTree(samples[:,:2]);lo=samples[:,:2].min(0);hi=samples[:,:2].max(0)
margin=max(hi-lo)*.045;n=115;xs=np.linspace(lo[0]-margin,hi[0]+margin,n);ys=np.linspace(lo[1]-margin,hi[1]+margin,n)
xx,yy=np.meshgrid(xs,ys);xy=np.c_[xx.ravel(),yy.ravel()];dist,idx=tree.query(xy,k=6)
w=1/np.maximum(dist,1)**2;z=(w*samples[idx,2]).sum(1)/w.sum(1);base=np.minimum(gaussian_filter(z.reshape(n,n),.8).ravel(),samples[idx[:,0],2])-4
infill=LocalInfill(samples,patch);after,stats=infill.apply(xy,base,4);inside=polygon_membership(xy,patch['polygon_xy_m'])
assert np.array_equal(after[~inside],base[~inside]);assert (after>=base-1e-9).all()
assert (after-base).max()>40 and (after-base>1).sum()>100
true_pit=(xy[:,0]>-200)&(xy[:,0]<1000)&(xy[:,1]<-900)
assert np.array_equal(after[true_pit],base[true_pit])
road_display=infill.apply(samples[:,:2],samples[:,2])[0]
ground_at_roads=infill.apply(samples[:,:2],samples[:,2]-4,4)[0]
assert np.allclose(road_display-ground_at_roads,4)
assert np.array_equal(road_display[~polygon_membership(samples[:,:2],patch['polygon_xy_m'])],samples[~polygon_membership(samples[:,:2],patch['polygon_xy_m']),2])
protected=read(ASSETS/'manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in protected['files'])
protocol=read(here.parents[2]/'experiment_protocol_20261023/protocol.json')
assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
before=read(here/'projects_preserved_before.json');assert all(sha(p)==h for p,h in before.items())
write(here/'contracts.json',{'passed':True,'grid_points':n*n,'changed_points':stats['changed_cells'],'maximum_ground_raise_m':stats['max_raise_m'],
      'outside_target_unchanged':True,'true_pit_bottom_unchanged':True,'road_ground_clearance_consistent':True,
      'display_road_samples_raised':int((road_display>samples[:,2]+.001).sum()),'maximum_road_display_raise_m':float((road_display-samples[:,2]).max()),
      'physical_inputs_unchanged':True,'old_project_files_unchanged':len(before),'protected_research_files_unchanged':len(protected['files'])})
print(json.dumps(read(here/'contracts.json')))
np.savez_compressed(here/'registered_fill.npz',xs=xs,ys=ys,before=base.reshape(n,n),after=after.reshape(n,n))
