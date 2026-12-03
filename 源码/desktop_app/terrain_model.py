"""Declared single-basin scenario elevation; no field-survey accuracy is implied."""
import math
import numpy as np


def radial_elevation(points, surface):
    a=np.asarray(points,dtype=float);c=np.asarray(surface['center_xy_m'],dtype=float)
    r=np.sqrt((a[...,0]-c[0])**2+((a[...,1]-c[1])*surface['north_south_radius_scale'])**2)
    return np.interp(r,surface['radius_knots_m'],surface['height_knots_m'])


def road_elevation(road,fraction):
    profile=road.get('elevation_profile')
    if profile:return float(np.interp(fraction,[p['fraction'] for p in profile],[p['z_m'] for p in profile]))
    a=road.get('z_start_m',road.get('z_start_sim_rel_m'));b=road.get('z_end_m',road.get('z_end_sim_rel_m'))
    if a is None or b is None:return None
    return float(a+(b-a)*fraction)


def sample_polyline(points,spacing=20):
    p=np.asarray(points,dtype=float);lens=np.linalg.norm(np.diff(p,axis=0),axis=1);length=float(lens.sum());cumulative=np.r_[0,np.cumsum(lens)]
    targets=np.unique(np.r_[cumulative,np.linspace(0,length,max(2,math.ceil(length/spacing)+1))])
    xy=np.column_stack([np.interp(targets,cumulative,p[:,i]) for i in range(2)])
    return xy,targets/max(length,1e-8),length
