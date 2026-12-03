"""Bounded, raise-only presentation repair. Physical route inputs stay immutable."""
import json,hashlib
import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.interpolate import RegularGridInterpolator
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter

_SURFACE_CACHE={}

def cached_infill(samples,patch):
    key=hashlib.sha256(np.ascontiguousarray(samples).tobytes()+json.dumps(patch,sort_keys=True).encode()).hexdigest()
    if key not in _SURFACE_CACHE:
        if len(_SURFACE_CACHE)>=4:_SURFACE_CACHE.pop(next(iter(_SURFACE_CACHE)))
        _SURFACE_CACHE[key]=LocalInfill(samples,patch)
    return _SURFACE_CACHE[key]


def road_fingerprint(mine):
    roads=[{k:r.get(k) for k in ['id','from','to','points_m','z_start_m','z_end_m','elevation_profile']} for r in mine['roads']]
    roads.sort(key=lambda r:r['id'])
    return hashlib.sha256(json.dumps(roads,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def polygon_membership(p,polygon):
    p=np.asarray(p);polygon=np.asarray(polygon);inside=np.zeros(len(p),dtype=bool)
    for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
        if abs(b[1]-a[1])>1e-10:
            inside^=((a[1]>p[:,1])!=(b[1]>p[:,1])) & (p[:,0]<(b[0]-a[0])*(p[:,1]-a[1])/(b[1]-a[1])+a[0])
    return inside


class LocalInfill:
    def __init__(self,samples,patch):
        self.patch=patch
        polygon=np.asarray(patch['polygon_xy_m'],dtype=float)
        anchors=samples
        if patch.get('method')=='surrounding-road-infill':
            anchors=samples[~polygon_membership(samples[:,:2],polygon)]
        coords,inverse=np.unique(np.round(anchors[:,:2],5),axis=0,return_inverse=True)
        heights=np.bincount(inverse,weights=anchors[:,2])/np.bincount(inverse)
        self.tin=LinearNDInterpolator(coords,heights,fill_value=np.nan)
        self.wall_surface=None;self.caps=[]
        if patch.get('wall_advances') or patch.get('cap_fills'):
            lo=samples[:,:2].min(0);hi=samples[:,:2].max(0);margin=max(hi-lo)*.045
            xs=np.linspace(lo[0]-margin,hi[0]+margin,115);ys=np.linspace(lo[1]-margin,hi[1]+margin,115)
            xx,yy=np.meshgrid(xs,ys);xy=np.c_[xx.ravel(),yy.ravel()]
            distance,index=cKDTree(samples[:,:2]).query(xy,k=6);weight=1/np.maximum(distance,1)**2
            raw=(weight*samples[index,2]).sum(1)/weight.sum(1)
            ground=np.minimum(gaussian_filter(raw.reshape(115,115),.8).ravel(),samples[index[:,0],2])-4
            base=_fill(xy,ground,patch,self.tin,4)[0]
            self.wall_surface=RegularGridInterpolator((ys,xs),base.reshape(115,115),bounds_error=False,fill_value=np.nan)
            current=self._apply_walls(xy,base.copy(),4)[0]
            for cap in patch.get('cap_fills',[]):
                outside=~polygon_membership(xy,cap['polygon_xy_m'])
                surface=LinearNDInterpolator(xy[outside],current[outside]+4,fill_value=np.nan)
                self.caps.append((cap,surface))
                current=_fill(xy,current,cap,surface,4)[0]

    def apply(self,points,ground,clearance=0):
        result,stats=_fill(points,ground,self.patch,self.tin,clearance)
        result,wall_stats=self._apply_walls(points,result,clearance)
        cap_stats=[]
        for cap,surface in self.caps:
            result,cap_stat=_fill(points,result,cap,surface,clearance)
            cap_stats.append({'id':cap['id'],**cap_stat})
        if wall_stats or cap_stats:
            if wall_stats:stats['wall_advances']=wall_stats
            if cap_stats:stats['cap_fills']=cap_stats
            stats.pop('outside_polygon_unchanged',None)
            stats['outside_registered_regions_unchanged']=True
            delta=result-np.asarray(ground)
            stats['total_changed_points']=int((delta>1e-5).sum())
            stats['total_maximum_raise_m']=float(delta.max())
        return result,stats

    def _apply_walls(self,points,result,clearance):
        p=np.asarray(points,dtype=float)
        wall_stats=[]
        for advance in self.patch.get('wall_advances',[]):
            inside=polygon_membership(p,advance['polygon_xy_m'])
            if not inside.any():continue
            selected=p[inside];polygon=np.asarray(advance['polygon_xy_m']);distance=np.full(len(selected),np.inf)
            for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
                d=b-a;t=np.clip(((selected-a)*d).sum(1)/max(float(d@d),1e-8),0,1)
                distance=np.minimum(distance,np.linalg.norm(selected-a-t[:,None]*d,axis=1))
            blend=np.clip(distance/advance.get('blend_width_m',110),0,1);blend=blend*blend*(3-2*blend)
            source=selected-blend[:,None]*np.asarray(advance['offset_xy_m'])
            candidate=self.wall_surface(source[:,[1,0]])+4-clearance
            delta=np.maximum(0,np.nan_to_num(candidate-result[inside],nan=0))
            result[inside]+=delta
            wall_stats.append({'id':advance['id'],'changed_points':int((delta>1e-5).sum()),'maximum_raise_m':float(delta.max()),'offset_xy_m':advance['offset_xy_m']})
        return result,wall_stats


def _fill(points,ground,patch,tin,clearance):
    p=np.asarray(points,dtype=float);polygon=np.asarray(patch['polygon_xy_m'],dtype=float)
    inside=np.zeros(len(p),dtype=bool);distance=np.full(len(p),np.inf)
    for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
        crossing=((a[1]>p[:,1])!=(b[1]>p[:,1]))
        if abs(b[1]-a[1])>1e-10:inside^=crossing & (p[:,0]<(b[0]-a[0])*(p[:,1]-a[1])/(b[1]-a[1])+a[0])
        d=b-a;t=np.clip(((p-a)*d).sum(1)/max(float(d@d),1e-8),0,1)
        distance=np.minimum(distance,np.linalg.norm(p-(a+t[:,None]*d),axis=1))
    result=np.asarray(ground,dtype=float).copy()
    if not inside.any():return result,{'changed_cells':0,'max_raise_m':0.}
    candidate=tin(p[inside])-clearance
    blend=np.clip(distance[inside]/patch.get('blend_width_m',120),0,1);blend=blend*blend*(3-2*blend)
    delta=np.maximum(0,np.nan_to_num(candidate-result[inside],nan=0))*blend
    result[inside]+=delta
    assert np.array_equal(result[~inside],np.asarray(ground)[~inside])
    assert np.all(result>=np.asarray(ground)-1e-9)
    return result,{'changed_cells':int((delta>1e-5).sum()),'max_raise_m':float(delta.max()),'outside_polygon_unchanged':True,
                   'physical_road_elevations_changed':False,'method':patch.get('method','original-road-tin')}


def local_fill(points,ground,samples,patch):
    return LocalInfill(samples,patch).apply(points,ground,patch.get('surface_clearance_m',4.))
