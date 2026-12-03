"""Check visual numerical compatibility and snapshot protected delivery inputs."""
import os
for key in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[key]='1'
from pathlib import Path
import numpy as np
from core import ASSETS,read,write,sha,DEFAULT_PROJECTS
from locations import SOFTWARE_HOME
from terrain_patch import LocalInfill,cached_infill,polygon_membership

here=Path(__file__).parent;work=here/'verification/product_20261116';old=here/'verification/drag_fill_20261106'
stored=np.load(old/'before_grid.npz');patch=read(ASSETS/'render/local_fill_20261106.json')
xx,yy=np.meshgrid(stored['xs'],stored['ys']);xy=np.c_[xx.ravel(),yy.ravel()]
base=LocalInfill(stored['samples'],read(old/'before_patch.json')).apply(xy,stored['base'].ravel(),4)[0]
surface=cached_infill(stored['samples'],patch);result,stats=surface.apply(xy,stored['base'].ravel(),4)
assert cached_infill(stored['samples'],patch) is surface
expected=read(old/'contracts.json')
inside=polygon_membership(xy,patch['cap_fills'][0]['polygon_xy_m'])
assert np.array_equal(base[~inside],result[~inside])
assert int((result>base+1e-5).sum())==expected['raised_grid_points']==63
assert abs(float((result-base).max())-expected['maximum_additional_raise_m'])<1e-8
points=xy[::137];ground=stored['base'].ravel()[::137]
scalar=np.array([surface.apply([p],[g])[0][0] for p,g in zip(points,ground)])
vector=surface.apply(points,ground)[0]
assert np.allclose(scalar,vector,atol=1e-8,rtol=0)
write(work/'visual_compatibility.json',dict(passed=True,display_patch_unchanged=True,physical_inputs_changed=False,
      cap_raised_grid_points=63,maximum_scalar_vector_difference_m=float(np.max(np.abs(scalar-vector))),cached_surface_reused=True,
      statistics=stats))
protected={p for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
for folder in [SOFTWARE_HOME/'当前矿场模板',SOFTWARE_HOME/'参考地图',Path('D:/boonray/矿区地图')]:
    protected.update(p for p in folder.rglob('*') if p.is_file())
manifest=read(ASSETS/'manifest.json');protected.update(Path(r['source']) for r in manifest['files'])
protocol=read(here.parent/'experiment_protocol_20261023/protocol.json')
protected.update(Path(r['path']) for r in protocol['source_archives'])
assert all(sha(r['source'])==r['source_sha256'] for r in manifest['files'])
assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
write(work/'protected_before_publish.json',{str(p):sha(p) for p in sorted(protected)})
print('Visual compatibility passed; protected files snapshotted:',len(protected))
