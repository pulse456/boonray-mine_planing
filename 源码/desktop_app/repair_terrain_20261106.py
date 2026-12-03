"""Repair current map exports and publish new project revisions; preserve archives."""
from pathlib import Path
from copy import deepcopy
import json,hashlib,shutil,re,math,sys,uuid
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix,vstack,hstack,eye
from core import read,write,sha,DEFAULT_PROJECTS,ASSETS
from terrain_model import radial_elevation,sample_polyline
from locations import SOFTWARE_HOME

MAP=Path(r'D:/boonray/矿区地图')
HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/terrain_20261106'
VERSION='single-basin-east-west-monotone-20261106'
ORIGIN=[89.25,44.83];R=6371008.8


def xy(ll):
    a=np.asarray(ll,dtype=float)
    return np.column_stack([np.radians(a[:,0]-ORIGIN[0])*R*math.cos(math.radians(ORIGIN[1])),np.radians(a[:,1]-ORIGIN[1])*R])


def basis(radius,knots):
    radius=np.asarray(radius);idx=np.clip(np.searchsorted(knots,radius,side='right')-1,0,len(knots)-2)
    t=np.clip((radius-knots[idx])/(knots[idx+1]-knots[idx]),0,1)
    out=np.zeros((len(radius),len(knots)));out[np.arange(len(radius)),idx]=1-t;out[np.arange(len(radius)),idx+1]=t
    return out


def fit(raw,facilities):
    floor=[f['lonlat'] for f in facilities if f['type']=='coal_unload'];center=xy(floor).mean(axis=0);scale=.65
    coords=xy([n['lonlat'] for n in raw['nodes']]);target=np.array([n['z_sim_rel_m'] for n in raw['nodes']])
    radius=lambda a:np.hypot(a[:,0]-center[0],(a[:,1]-center[1])*scale)
    max_r=math.ceil(float(radius(coords).max())/100)*100
    knots=np.unique(np.r_[0,150,np.linspace(300,max_r,25)])
    B=basis(radius(coords),knots);nk=len(knots);nn=len(coords)
    rows=[];limits=[]
    for road in raw['roads_all']:
        a,_,_=sample_polyline(xy(road['geometry_lonlat']),15)
        D=np.diff(basis(radius(a),knots),axis=0);dist=np.linalg.norm(np.diff(a,axis=0),axis=1)
        rows.extend(D);limits.extend(dist*.0995)
    G=np.asarray(rows);zero=np.zeros((len(G),nn))
    # L1 fit to historical scenario heights, under radial monotonicity and a
    # <=10% along-road scenario grade. Smoothness controls the radial profile.
    D2=np.zeros((nk-2,nk))
    for i in range(nk-2):
        a=knots[i+1]-knots[i];b=knots[i+2]-knots[i+1]
        D2[i,i]=1/a;D2[i,i+1]=-1/a-1/b;D2[i,i+2]=1/b
    ns=nk-2;total=nk+nn+ns
    def block(a,b=None,c=None):return hstack([csr_matrix(a),csr_matrix((len(a),nn)) if b is None else csr_matrix(b),csr_matrix((len(a),ns)) if c is None else csr_matrix(c)],format='csr')
    mono=np.eye(nk)[:-1]-np.eye(nk)[1:]
    A=vstack([block(G),block(-G),block(mono),block(B,-np.eye(nn)),block(-B,-np.eye(nn)),block(D2,c=-np.eye(ns)),block(-D2,c=-np.eye(ns))],format='csr')
    rhs=np.r_[limits,limits,np.zeros(nk-1),target,-target,np.zeros(ns*2)]
    bounds=[(0,260)]*nk+[(0,None)]*(nn+ns);bounds[0]=(0,0);bounds[1]=(0,0);bounds[nk-1]=(260,260)
    result=linprog(np.r_[np.zeros(nk),np.ones(nn),np.full(ns,1000)],A_ub=A,b_ub=rhs,bounds=bounds,method='highs')
    if not result.success:raise ValueError('高程约束不可行：'+result.message)
    surface={'schema':'single-basin-radial.v1','version':VERSION,'center_xy_m':center.tolist(),'center_lonlat':np.mean(floor,axis=0).tolist(),
        'origin_lonlat':ORIGIN,'earth_radius_m':R,'north_south_radius_scale':scale,'radius_knots_m':knots.tolist(),'height_knots_m':result.x[:nk].tolist(),
        'floor_radius_m':150,'relative_height_max_m':260,'east_west_monotone':True,'north_south_single_basin':True,'grade_limit_pct':10,
        'source':'user-directed scenario geometry correction; constrained fit to previous simulated elevations; not surveyed',
        'fit_method':'monotone radial piecewise-linear profile, L1 fit and slope smoothness under along-road grade limits'}
    # Verify the continuous surface on many latitude transects, not just node pairs.
    lo=coords.min(axis=0);hi=coords.max(axis=0);errors=[]
    for north in np.linspace(lo[1],hi[1],80):
        for side,end in [(-1,lo[0]),(1,hi[0])]:
            xx=np.linspace(center[0],end,160);zz=radial_elevation(np.column_stack([xx,np.full(len(xx),north)]),surface)
            errors.append(float(np.min(np.diff(zz))))
    assert min(errors)>=-1e-7
    new_z=radial_elevation(coords,surface)
    report={'passed':True,'version':VERSION,'nodes':len(coords),'roads':len(raw['roads_all']),
        'east_west_transects':160,'monotonicity_min_delta_m':min(errors),'height_min_m':float(new_z.min()),'height_max_m':float(new_z.max()),
        'node_correction_rms_m':float(np.sqrt(np.mean((new_z-target)**2))),'node_correction_max_abs_m':float(np.max(np.abs(new_z-target))),
        'grade_limit_pct':10,'surveyed':False,'new_simulation_runs':0}
    return surface,report


def correct_raw(raw,facilities,surface):
    d=deepcopy(raw);coords=xy([n['lonlat'] for n in d['nodes']]);z=radial_elevation(coords,surface)
    for node,height in zip(d['nodes'],z):node.update(z_sim_rel_m=float(height),elevation_source=VERSION)
    max_grade=0
    for road in d['roads_all']:
        points,frac,L=sample_polyline(xy(road['geometry_lonlat']),15);heights=radial_elevation(points,surface)
        road.update(z_start_sim_rel_m=float(heights[0]),z_end_sim_rel_m=float(heights[-1]),elevation_source=VERSION,
                    elevation_profile=[{'fraction':float(t),'z_m':float(h)} for t,h in zip(frac,heights)])
        max_grade=max(max_grade,float(np.max(np.abs(np.diff(heights)/np.maximum(np.linalg.norm(np.diff(points,axis=0),axis=1),1e-8))*100)))
    assert max_grade<=10.00001,max_grade
    # New constant-height scenario contours replace road-aligned proxy contours.
    px=np.array([n['px'] for n in d['nodes']]);affine=np.linalg.lstsq(np.column_stack([coords,np.ones(len(coords))]),px,rcond=None)[0]
    contours=[]
    for level in range(15,260,15):
        r=float(np.interp(level,surface['height_knots_m'],surface['radius_knots_m']));angle=np.linspace(0,2*math.pi,361)
        cx,cy=surface['center_xy_m'];p=np.column_stack([cx+r*np.cos(angle),cy+r*np.sin(angle)/surface['north_south_radius_scale']])
        pixels=np.column_stack([p,np.ones(len(p))])@affine
        contours.append({'id':f'EW_CONTOUR_{level:03d}','bench_group':f'L{level//15:02d}','z_rel_m':level,'pts':pixels.tolist(),
                         'role':'single_basin_scenario_contour','not_a_survey_contour':True,'elevation_source':VERSION})
    d['contour_guides']=contours;d['metadata'].update(elevation_revision=VERSION,terrain_surface=surface,all_elevations_simulated=True,
        warning='User-directed single-basin scenario correction, not survey terrain. Archived experiment maps are retained separately.')
    byroad={r['id']:r for r in d['roads_all']}
    for edge in d.get('edges',[]):
        road=byroad.get(edge.get('base_road_id'))
        if road:
            reverse=edge.get('from')==road['to'];a,b=road['z_start_sim_rel_m'],road['z_end_sim_rel_m']
            edge.update(z_start_sim_rel_m=b if reverse else a,z_end_sim_rel_m=a if reverse else b,elevation_source=VERSION)
    fixed=[]
    for original in facilities:
        f=deepcopy(original);road=byroad[f['snapped_road_id']];t=f['snap_fraction'];profile=road['elevation_profile']
        height=np.interp(t,[a['fraction'] for a in profile],[a['z_m'] for a in profile]);f.update(z_sim_rel_m=float(height),elevation_source=VERSION,
            grade_pct=100*(road['z_end_sim_rel_m']-road['z_start_sim_rel_m'])/max(road['length_m'],1e-8))
        fixed.append(f)
    return d,fixed,max_grade


def main():
    WORK.mkdir(parents=True,exist_ok=True);raw=read(MAP/'Tianchi_full_routable_road_only (1).json');fac=read(MAP/'Tianchi_facilities_only.json')
    surface,report=fit(raw,fac['facilities']);fixed,newfac,max_grade=correct_raw(raw,fac['facilities'],surface);report['max_sampled_road_grade_pct']=max_grade
    write(WORK/'surface.json',surface);write(WORK/'corrected_roads.json',fixed);new=deepcopy(fac);new['facilities']=newfac;new['metadata'].update(elevation_revision=VERSION,terrain_surface=surface);write(WORK/'corrected_facilities_mixed.json',new)
    spoil=read(MAP/'Tianchi_facilities_only (1).json');_,sf,_=correct_raw(raw,spoil['facilities'],surface);spoil['facilities']=sf;spoil['metadata'].update(elevation_revision=VERSION,terrain_surface=surface);write(WORK/'corrected_facilities_spoil.json',spoil)
    write(WORK/'repair_report.json',report);print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    raise RuntimeError('此全矿圆坑方案已撤回。当前使用publish_local_fill_20261106.py，不应重跑此历史入口。')
