"""Native Qt Quick 3D presentation. Read-only consumer of model and replay snapshots."""
import math
import json,hashlib,os,uuid
import sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter
from terrain_model import radial_elevation,road_elevation
from terrain_patch import road_fingerprint,LocalInfill,cached_infill
from road_traffic import policy as traffic_policy
from PySide6.QtCore import QObject, Signal, Property, Slot, QUrl, QByteArray, QAbstractListModel, QModelIndex, Qt
from PySide6.QtGui import QVector3D
from PySide6.QtQuick3D import QQuick3DGeometry
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QCheckBox,
                               QComboBox, QApplication, QDialog, QInputDialog, QMessageBox)

PALETTE={'coal_shovel':'#3fd1bd','overburden_shovel':'#ffc260','coal_unload':'#a495ff',
         'spoil_dump':'#d6a66c','swap_station':'#5aabff','parking':'#c8d4e1'}


class Mesh(QQuick3DGeometry):
    def __init__(self,kind='generic'):
        super().__init__();self.kind=kind
    def set_triangles(self, triangles, colors=None,texture_uv=None):
        self.clear()
        a=np.asarray(triangles,dtype=np.float32).reshape(-1,3,3)
        if not len(a):self.update();return
        normal=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]);normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-9)
        if colors is None:colors=np.ones((len(a),4),dtype=np.float32)
        colors=np.asarray(colors,dtype=np.float32).copy()
        if self.kind=='terrain':
            colors[:,:3]*=np.array([1.1,1.08,1.04])
        if self.kind=='road':
            main=colors[:,:3].max(axis=1)<.3
            colors[main,:3]=[.256,.239,.218]
            colors[~main,:3]*=1.18
        # Dominant-plane UVs and matching tangent frames provide fine detail
        # without displacing a single terrain or road vertex.
        floor=np.abs(normal[:,1])>.6;wall_x=(~floor)&(np.abs(normal[:,0])>np.abs(normal[:,2]))
        tangent=np.tile([1.,0,0],(len(a),1));tangent[wall_x]=np.c_[np.zeros(wall_x.sum()),np.zeros(wall_x.sum()),-np.sign(normal[wall_x,0])]
        tangent[(~floor)&(~wall_x),0]=np.sign(normal[(~floor)&(~wall_x),2])
        tangent-=normal*(normal*tangent).sum(axis=1)[:,None];tangent/=np.maximum(np.linalg.norm(tangent,axis=1,keepdims=True),1e-9)
        bitangent=np.cross(normal,tangent)
        uv=np.empty((len(a),3,2),dtype=np.float32)
        uv[:,:,0]=(a*tangent[:,None,:]).sum(axis=2)/3.2
        uv[:,:,1]=(a*bitangent[:,None,:]).sum(axis=2)/3.2
        if texture_uv is not None:
            uv=np.asarray(texture_uv,np.float32).reshape(-1,3,2)
            e1=a[:,1]-a[:,0];e2=a[:,2]-a[:,0];d1=uv[:,1]-uv[:,0];d2=uv[:,2]-uv[:,0]
            det=d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0];den=np.where(np.abs(det)<1e-8,1,det)
            tangent=(e1*d2[:,1,None]-e2*d1[:,1,None])/den[:,None]
            tangent-=normal*(normal*tangent).sum(axis=1)[:,None];tangent/=np.maximum(np.linalg.norm(tangent,axis=1,keepdims=True),1e-8)
            bitangent=np.cross(normal,tangent)
        vertex_colors=np.repeat(colors,3,axis=0)
        if self.kind=='terrain':
            p=a.reshape(-1,3);variation=.93+.09*np.sin(p[:,0]*.023+p[:,2]*.011)+.03*np.cos(p[:,2]*.087-p[:,0]*.018+np.sin(p[:,0]*.068)*2)+.045*np.sin(.24*p[:,2]+.13*p[:,0]+np.sin(p[:,2]*.19)*2)
            vertex_colors[:,:3]*=variation[:,None]
        v=np.concatenate([a.reshape(-1,3),np.repeat(normal,3,axis=0),vertex_colors,uv.reshape(-1,2),np.repeat(tangent,3,axis=0),np.repeat(bitangent,3,axis=0)],axis=1).astype(np.float32)
        self.setStride(72);self.setVertexData(QByteArray(v.tobytes()))
        sem=QQuick3DGeometry.Attribute.Semantic;typ=QQuick3DGeometry.Attribute.ComponentType.F32Type
        for semantic,offset in [(sem.PositionSemantic,0),(sem.NormalSemantic,12),(sem.ColorSemantic,24),(sem.TexCoord0Semantic,40),(sem.TangentSemantic,48),(sem.BinormalSemantic,60)]:self.addAttribute(semantic,offset,typ)
        self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
        self.setBounds(QVector3D(*a.reshape(-1,3).min(axis=0)),QVector3D(*a.reshape(-1,3).max(axis=0)));self.update()


def material_bank(coal):
    # Shared deterministic display mesh in shovel-local coordinates.
    rng=np.random.default_rng(611 if coal else 615)
    triangles=[];colors=[]
    tone=np.array([.052,.058,.068] if coal else [.39,.20,.095])
    def facet(a,b,c,tint):
        triangles.append([a,b,c]);colors.append([*(tone*tint*rng.uniform(.78,1.22)),1.])
    def mound(x,z,width,depth,height,n):
        last=None
        for rad,level,tint in [(1,-.27,.73),(.82,.30,.96),(.63,.58,.53),(.57,.66,.97),(.22,.94,1.24),(0,1,1.1)]:
            ring=[]
            for angle in np.linspace(0,math.tau,n,endpoint=False):
                r=rng.uniform(.88,1.12)*rad
                ring.append([x+width*r*math.cos(angle),height*(level+rad*rng.uniform(-.065,.065)),z+depth*r*math.sin(angle)])
            if last:
                for k in range(n):
                    facet(last[k-1],ring[k-1],last[k],tint)
                    if rad:facet(last[k],ring[k-1],ring[k],tint)
            last=ring
    # Flared footing supports the working pad on stepped terrain.
    def pad(angle,down):
        return [2+(14+down*6)*math.cos(angle),-.14-16*down,(13+down*6)*math.sin(angle)]
    for a,b in zip(np.linspace(0,math.tau,33)[:-1],np.linspace(0,math.tau,33)[1:]):
        A,B,C,D=pad(a,0),pad(b,0),pad(b,1),pad(a,1)
        triangles.extend([[[2,-.14,0],B,A],[A,B,C],[A,C,D]])
        colors.extend([[.23,.20,.16,1],[.27,.215,.162,1],[.27,.215,.162,1]])
    for j in range(4):mound(7.6+j*.6,-7+j*5,4.8,6.4,rng.uniform(3.4,6.1),18)
    for j in range(72):mound(rng.uniform(2.8,6.6),rng.uniform(-10,11),rng.uniform(.19,.78),rng.uniform(.35,.95),rng.uniform(.22,1),5)
    mesh=Mesh();mesh.set_triangles(triangles,colors)
    return mesh

class VehicleModel(QAbstractListModel):
    """Update positions without rebuilding 100 vehicle meshes on each replay tick."""
    def __init__(self):super().__init__();self.rows=[]
    def roleNames(self):return {Qt.ItemDataRole.UserRole+1:b'modelData'}
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role==Qt.ItemDataRole.UserRole+1:return self.rows[index.row()]
    def replace(self,rows):
        if [r['id'] for r in rows]!=[r['id'] for r in self.rows]:
            self.beginResetModel();self.rows=rows;self.endResetModel()
        else:
            self.rows=rows
            if rows:self.dataChanged.emit(self.index(0),self.index(len(rows)-1),[Qt.ItemDataRole.UserRole+1])


class SceneData(QObject):
    changed=Signal();vehiclesChanged=Signal();selectionChanged=Signal();facilitySelectionChanged=Signal();trafficChanged=Signal()
    picked=Signal(dict)
    def __init__(self):
        super().__init__();self.coal=material_bank(True);self.spoil=material_bank(False);self.terrain=Mesh('terrain');self.roads=Mesh('road');self.markings=Mesh();self.detailsGeometry=Mesh();self._fac=[];self._all_fac=[];self._show_reserved=False;self._vehicles=[];self.vehicle_model=VehicleModel();self._selected='';self._selected_facility=None;self._facility_counts={};self.mine=None;self.radius=450.;self._index={};self.path_cache={};self.terrain_stats={}
        self._traffic_markers=[];self._traffic_stations={}
        self._swap_yard={};self._yard_layout=None
        self._motion_paths=[];self._motion={};self._moving_roads={}
    coalGeometry=Property(QObject,lambda s:s.coal,constant=True)
    spoilGeometry=Property(QObject,lambda s:s.spoil,constant=True)
    terrainGeometry=Property(QObject,lambda s:s.terrain,constant=True)
    roadGeometry=Property(QObject,lambda s:s.roads,constant=True)
    markingGeometry=Property(QObject,lambda s:s.markings,constant=True)
    detailGeometry=Property(QObject,lambda s:s.detailsGeometry,constant=True)
    facilities=Property('QVariantList',lambda s:s._fac,notify=changed)
    swapYard=Property('QVariantMap',lambda s:s._swap_yard,notify=changed)
    shovelPaths=Property('QVariantList',lambda s:s._motion_paths,notify=changed)
    vehicles=Property(QObject,lambda s:s.vehicle_model,constant=True)
    workPhase=Property('QVariantMap',lambda s:{v['location']:v['phase'] for v in s._vehicles if v.get('state')=='loading' and 'phase' in v},notify=vehiclesChanged)
    vehicleSnapshot=Property('QVariantList',lambda s:s._vehicles,notify=vehiclesChanged)
    sceneRadius=Property(float,lambda s:s.radius,notify=changed)
    pitCenter=Property(QVector3D,lambda s:getattr(s,'_pit_center',QVector3D()),notify=changed)
    selectedId=Property(str,lambda s:s._selected,notify=selectionChanged)
    selectedFacility=Property('QVariantMap',lambda s:s._selected_facility or {},notify=facilitySelectionChanged)
    trafficMarkers=Property('QVariantList',lambda s:s._traffic_markers,notify=trafficChanged)
    fleetSummary=Property('QVariantMap',lambda s:dict(total=len(s._vehicles),loaded=sum(v.get('loaded',False) for v in s._vehicles),low=sum(v.get('soc',100)<25 for v in s._vehicles)),notify=vehiclesChanged)

    def project(self,lonlat):
        md=self.mine['metadata'];lon,lat=md['origin_lonlat'];r=md.get('earth_radius_m',6371008.8)
        return [math.radians(lonlat[0]-lon)*r*math.cos(math.radians(lat)),math.radians(lonlat[1]-lat)*r]

    def xyz(self,xy,z):
        # QVariantMap must contain Python scalars. NumPy scalar objects otherwise
        # reach QML as opaque wrappers and vector3d silently receives -1 coordinates.
        return [float((xy[0]-self.center[0])*.1),float((z-self.zbase)*.22),float(-(xy[1]-self.center[1])*.1)]

    def display_height(self,xy,height):
        fill=getattr(self,'_display_infill',None)
        if fill is None:return height
        return float(fill.apply(np.asarray([xy]),np.asarray([height]))[0][0])

    def height(self,xy):
        dist,ids=self.tree.query(np.asarray(xy),k=min(4,len(self.samples)))
        dist=np.atleast_1d(dist);ids=np.atleast_1d(ids)
        if dist[0]<.001:return float(self.samples[ids[0],2])
        w=1/np.maximum(dist,1)**2
        return float(np.dot(w,self.samples[ids,2])/w.sum())

    def load(self,mine):
        self._traffic_markers=[];self._traffic_stations={};self.trafficChanged.emit()
        self._selected_facility=None;self._facility_counts={};self.facilitySelectionChanged.emit()
        self._motion={};self._motion_paths=[]
        if self.mine is not None and self.mine==mine:
            self.update_shovels(0.,reset=True)
            self._vehicles=[];self.vehicle_model.replace([]);self._index={};self._selected='';self.vehiclesChanged.emit();self.selectionChanged.emit();return
        self.mine=mine;nodes={str(n['id']):n for n in mine.get('nodes',[])};self.segment_points={};samples=[];pieces=[]
        roads=mine.get('roads',[])
        for road in roads:
            pts=road.get('points_m',[])
            if len(pts)<2:continue
            if road.get('elevation_profile'):
                from terrain_model import sample_polyline
                pts,_,_=sample_polyline(pts,15);pts=pts.tolist()
            a=road.get('z_start_m',road.get('z_start_sim_rel_m',nodes.get(str(road.get('from')),{}).get('z_m',0)))
            b=road.get('z_end_m',road.get('z_end_sim_rel_m',nodes.get(str(road.get('to')),{}).get('z_m',a)))
            lens=np.linalg.norm(np.diff(np.asarray(pts),axis=0),axis=1);total=max(float(sum(lens)),1e-8);cum=0.;path=[]
            for i,p in enumerate(pts):
                if i:cum+=lens[i-1]
                z=road_elevation(road,cum/total)
                if z is None:z=float(a or 0)+(float(b or 0)-float(a or 0))*cum/total
                path.append([*p,z]);samples.append([*p,z])
            if road.get('direction',road.get('direction_rule',''))!='closed' and not road.get('blocked'):
                p=traffic_policy(road)
                if p['mode']=='ordinary':
                    pieces.append((path,p))
                else:
                    positions=np.r_[0.,np.cumsum(lens)]/total
                    for start,end,controlled in [(0,p['start_fraction'],False),
                                                 (p['start_fraction'],p['end_fraction'],True),
                                                 (p['end_fraction'],1,False)]:
                        if end-start<1e-9:continue
                        at=np.r_[start,positions[(positions>start)&(positions<end)],end]
                        points=np.column_stack([np.interp(at,positions,np.asarray(path)[:,k]) for k in range(3)]).tolist()
                        pieces.append((points,p if controlled else traffic_policy({})))
        if not samples:
            for s in mine.get('segments',[]):
                p=[[x,y,s.get('z_start_m',0)] for x,y in s['points_m']];pieces.append((p,traffic_policy({})));samples.extend(p)
        dense=[]
        for path,_ in pieces:
            for a,b in zip(path,path[1:]):
                for t in np.linspace(0,1,max(2,int(math.dist(a[:2],b[:2])/18)+1)):dense.append(np.asarray(a)*(1-t)+np.asarray(b)*t)
        self.samples=np.asarray(dense or samples,dtype=float);self.tree=cKDTree(self.samples[:,:2]);lo=self.samples[:,:2].min(axis=0);hi=self.samples[:,:2].max(axis=0);self.center=(lo+hi)/2;self.zbase=float(self.samples[:,2].min())
        self.radius=max(float(max(hi-lo))*.065,80)
        from locations import SOFTWARE_HOME
        from core import ASSETS
        patch=mine['metadata'].get('terrain_local_patch')
        patch_path=ASSETS/'render/local_fill_20261106.json'
        if patch_path.exists():
            default_patch=json.loads(patch_path.read_text(encoding='utf8'))
            if patch is None or patch.get('version') in default_patch.get('replaces_versions',['original-bench-local-display-fill-20261106']):patch=default_patch
        if patch is not None and road_fingerprint(mine) not in patch['compatible_road_fingerprints']:patch=None
        infill=cached_infill(self.samples,patch) if patch else None
        self._display_infill=infill if patch and patch.get('align_display_roads') else None
        low_samples=self.samples[self.samples[:,2]<=np.percentile(self.samples[:,2],22)]
        low_center=np.median(low_samples,axis=0);self._pit_center=QVector3D(*self.xyz(low_center[:2],low_center[2]))
        formation=[];road_tri=[];road_colors=[];road_uv=[];marks=[];detail_tri=[];detail_colors=[]
        def ribbon(a,b,width,raise_y,tri,colors=None,color=None):
            a=np.array(a,dtype=float);b=np.array(b,dtype=float);a[1]+=raise_y;b[1]+=raise_y
            delta=b-a;side=np.array([-delta[2],0,delta[0]]);side*=width/2/max(np.linalg.norm(side),1e-8)
            tri.extend([[a-side,b-side,b+side],[a-side,b+side,a+side]])
            if tri is road_tri:
                start=cumulative/6.;end=start+np.linalg.norm(b-a)/6.
                road_uv.extend([[[0,start],[0,end],[1,end]],[[0,start],[1,end],[1,start]]])
            if colors is not None:colors.extend([color,color])
        for original_path,p in pieces:
            width=p['width_m']*.1 if p['width_m'] is not None else 2.4
            shoulder=width+.6
            shoulder_color={'ordinary':[.40,.34,.25,1],'passing':[.26,.48,.45,1],
                            'single':[.55,.36,.20,1]}[p['mode']]
            path=original_path
            if self._display_infill:
                path=[]
                for a,b in zip(original_path,original_path[1:]):
                    steps=max(1,math.ceil(math.dist(a[:2],b[:2])/15))
                    path.extend((np.asarray(a)*(1-t)+np.asarray(b)*t).tolist() for t in np.linspace(0,1,steps+1)[:-1])
                path.append(original_path[-1])
                heights=self._display_infill.apply(np.asarray(path)[:,:2],np.asarray(path)[:,2])[0]
                path=[[p[0],p[1],float(z)] for p,z in zip(path,heights)]
            cumulative=0.
            for a,b in zip(path,path[1:]):
                aa=np.array(self.xyz(a[:2],a[2]));bb=np.array(self.xyz(b[:2],b[2]))
                formation.extend(np.linspace(aa,bb,max(2,math.ceil(np.linalg.norm(bb-aa)/.45)+1)))
                ribbon(aa,bb,shoulder,.18,road_tri,road_colors,shoulder_color)
                ribbon(aa,bb,width,.22,road_tri,road_colors,[.14,.18,.21,1])
                # Compacted tracks, shoulder edges and low safety berms are
                # illustration geometry, not new lanes or capacity constraints.
                delta=bb-aa;side=np.array([-delta[2],0,delta[0]]);side/=max(float(np.linalg.norm(side)),1e-8)
                # Wheel compaction is in the longitudinal PBR texture, not a
                # flat, untextured stripe laid over the gravel.
                for sign in [-1,1]:
                    # Compacted shoulder rolls over into a sloping gravel bank.
                    profile=[(0,.212),(.11,.31),(.20,.31),(.31,.165),(3.52,-3.85)]
                    for i,((d,h),(e,k)) in enumerate(zip(profile,profile[1:])):
                        left=side*sign*(width*.5+d)+[0,h,0]
                        right=side*sign*(width*.5+e)+[0,k,0]
                        pts=[aa+left,bb+left,bb+right,aa+right]
                        if sign<0:pts.reverse()
                        detail_tri.extend([pts[:3],[pts[0],pts[2],pts[3]]])
                        detail_colors.extend([[c*[.88,1.14,.81,.94][i] for c in shoulder_color[:3]]+[1]]*2)
                length=float(np.linalg.norm(bb-aa));direction=(bb-aa)/max(length,1e-8)
                # Repeating center dashes continue across vertices. Widths and paint
                # are display conventions, not measured road engineering attributes.
                offset=(-cumulative)%3.2
                while offset<length:
                    end=min(length,offset+1.35)
                    if end>offset and p['mode']!='single':ribbon(aa+direction*offset,aa+direction*end,.07,.26,marks)
                    offset+=3.2
                cumulative+=length
            for vertex_index,a in enumerate(path):
                if 0<vertex_index<len(path)-1:
                    before=np.asarray(path[vertex_index][:2])-path[vertex_index-1][:2];after=np.asarray(path[vertex_index+1][:2])-path[vertex_index][:2]
                    cosine=float(np.dot(before,after)/max(np.linalg.norm(before)*np.linalg.norm(after),1e-8))
                    if cosine>math.cos(math.radians(12)):continue
                center=np.array(self.xyz(a[:2],a[2]))
                for radius,raise_y,color in [(shoulder/2,.18,shoulder_color),(width/2,.22,[.14,.18,.21,1])]:
                    c=center+[0,raise_y,0]
                    for angle in np.linspace(0,2*math.pi,13)[:-1]:
                        b=c+[math.cos(angle)*radius,0,math.sin(angle)*radius];d=c+[math.cos(angle+math.pi/6)*radius,0,math.sin(angle+math.pi/6)*radius]
                        road_tri.append([c,d,b]);road_colors.append(color);road_uv.append([[.5,0],[.5+(d[0]-c[0])/(radius*2),(d[2]-c[2])/6],[.5+(b[0]-c[0])/(radius*2),(b[2]-c[2])/6]])
        self.roads.set_triangles(road_tri,road_colors,road_uv);self.markings.set_triangles(marks);self.detailsGeometry.set_triangles(detail_tri,detail_colors)
        cache_key=hashlib.sha256(('bench-render.v6.1:'+json.dumps(mine,sort_keys=True,separators=(',',':'))+json.dumps(patch,sort_keys=True)).encode()).hexdigest()
        cache=SOFTWARE_HOME/'显示缓存/v6'/('terrain_'+cache_key+'.npz')
        cached=False
        if cache.exists():
            try:
                with np.load(cache,allow_pickle=False) as saved:
                    tri=saved['tri'];colors=saved['colors'];self.terrain_stats=json.loads(str(saved['stats'].item()))
                    assert len(tri)<600000 and np.isfinite(tri).all()
                    self.terrain.set_triangles(tri,colors);cached=True
            except (OSError,ValueError,KeyError,AssertionError):pass
        if not cached:
            # Terrain is a visualization-only interpolation of scenario road heights.
            # It is never fed back to routing, grade estimates or energy calculations.
            n=154;margin=max(hi-lo)*.045;xs=np.linspace(lo[0]-margin,hi[0]+margin,n);ys=np.linspace(lo[1]-margin,hi[1]+margin,n)
            xx,yy=np.meshgrid(xs,ys);xy=np.column_stack([xx.ravel(),yy.ravel()]);dist,idx=self.tree.query(xy,k=min(6,len(samples)))
            w=1/np.maximum(dist,1)**2;zz=(w*self.samples[idx,2]).sum(axis=1)/w.sum(axis=1)
            surface_model=mine['metadata'].get('terrain_surface')
            if surface_model:
                zz=np.maximum(0,radial_elevation(xy,surface_model)-.6)
            else:
                smooth=gaussian_filter(zz.reshape(n,n),.8).ravel()
                zz=np.minimum(smooth,self.samples[idx[:,0],2])-4
            patch_stats=None
            if infill:zz,patch_stats=infill.apply(xy,zz,patch.get('surface_clearance_m',4.))
            verts=np.column_stack([(xy[:,0]-self.center[0])*.1,zz,-(xy[:,1]-self.center[1])*.1]).reshape(n,n,3)
            tri=[];colors=[];zrange=max(float(np.ptp(zz)),1);wall_count=0;levels=set()
            def clip(poly,level,above):
                out=[]
                for a,b in zip(poly,poly[1:]+poly[:1]):
                    ina=a[1]>=level-1e-7 if above else a[1]<=level+1e-7
                    inb=b[1]>=level-1e-7 if above else b[1]<=level+1e-7
                    if ina:out.append(a)
                    if ina!=inb:
                        t=(level-a[1])/(b[1]-a[1]);out.append(a+t*(b-a))
                return out
            zz_min=float(zz.min())
            def surface(poly):
                nonlocal wall_count
                min_z=min(v[1] for v in poly);max_z=max(v[1] for v in poly)
                low=math.floor(min(p[1] for p in poly)/15);high=math.floor(max(p[1] for p in poly)/15)
                for band in range(low,high+1):
                    lower=band*15;upper=lower+15;p=clip(clip(poly,lower,True),upper,False)
                    if len(p)<3:continue
                    levels.add(band);y=(lower-self.zbase)*.22
                    h=(lower-zz_min)/zrange
                    dust=np.array([.25,.215,.18])+h*np.array([.31,.225,.145])
                    rock=dust*np.array([.79,.7,.61])*(.86+.14*math.cos(band*2.7))
                    # Map each contour to a tread, talus, darker seam and exposed face.
                    cuts=(0,10.4,11.9,12.45,15)
                    heights=(0,0,.72,1.26,3.3)
                    for i,base in enumerate([dust,rock*.86,rock*.46,rock]):
                        if min_z>=lower+cuts[i+1] or max_z<lower+cuts[i]:continue
                        q=clip(clip(p,lower+cuts[i],True),lower+cuts[i+1],False)
                        if len(q)<3:continue
                        ratio=(heights[i+1]-heights[i])/(cuts[i+1]-cuts[i])
                        points=[[v[0],y+heights[i]+(v[1]-lower-cuts[i])*ratio,v[2]] for v in q]
                        for k in range(1,len(q)-1):
                            tri.append([points[0],points[k],points[k+1]])
                            colors.append([*base,1])
                            if i:wall_count+=1
            for j in range(n-1):
                for i in range(n-1):
                    a,b,c,d=verts[j,i],verts[j,i+1],verts[j+1,i+1],verts[j+1,i]
                    surface([a,b,c]);surface([a,c,d])
            # Blend only the display surface around road centreline samples.
            # The original assignment network, road mesh and recorded Z remain untouched.
            if formation:
                road=np.asarray(formation)
                xyz=np.asarray(tri).reshape(-1,3)
                d,ix=cKDTree(road[:,[0,2]]).query(xyz[:,[0,2]],k=3)
                weights=1/(.01+d*d)
                bed=(road[ix,1]*weights).sum(axis=1)/weights.sum(axis=1)-.23
                blend=np.clip((6.8-d[:,0])/5.4,0,1)
                xyz[:,1]+=np.maximum(0,bed-xyz[:,1])*blend**2*(3-2*blend)
                tri=xyz.reshape(-1,3,3)
            self.terrain_stats={'bench_height_m' :15,'horizontal_treads':True,'roadside_blend':True,'vertical_riser_triangles':0,'inclined_faces':wall_count,'levels':len(levels),'triangles':len(tri),'surveyed':False,'surface_revision':mine['metadata'].get('elevation_revision','legacy_interpolation'),'local_fill':patch_stats}
            self.terrain.set_triangles(tri,colors)
            try:
                cache.parent.mkdir(parents=True,exist_ok=True);temporary=cache.with_name(cache.name+'.'+uuid.uuid4().hex+'.writing')
                with temporary.open('wb') as handle:np.savez_compressed(handle,tri=np.asarray(tri,dtype=np.float32),colors=np.asarray(colors,dtype=np.float32),stats=json.dumps(self.terrain_stats))
                os.replace(temporary,cache)
            except OSError:pass
        self.terrain_stats['display_roads_and_facilities_aligned']=bool(self._display_infill)
        self.terrain_stats['display_patch_version']=patch.get('version') if patch else None
        from swap_yard import layout as yard_layout,local_point
        self._yard_layout=yard_layout(mine)
        self._swap_yard={}
        self._moving_roads={road['id']:road for road in roads}
        if self._yard_layout:
            yard=self._yard_layout
            height=self.display_height(yard['center'],yard['z_m'])
            x,y,z=self.xyz(yard['center'],height)
            self._swap_yard=dict(x=x,y=y+.19,z=z,heading=yard['heading'],slots=len(yard['slots']),
                                connectors=yard['connectors'])
        self._fac=[]
        for f in mine['facilities']:
            xy=f['xy'];z=f.get('z_m');z=self.height(xy) if z is None else float(z)
            x,y,depth=self.xyz(xy,self.display_height(xy,z))
            road=next((r for r in roads if r['id']==f.get('road_id')),None);heading=0.
            if road and len(road.get('points_m',[]))>1:
                points=road['points_m'];nearest=min(range(len(points)-1),key=lambda i:math.dist(f['xy'],points[i]))
                a,b=points[nearest],points[nearest+1];heading=math.degrees(math.atan2(b[0]-a[0],-(b[1]-a[1])))
            display=dict(id=f['id'],label=f.get('label',f['id']),kind=f['type'],color=PALETTE.get(f['type'],'#c8d4e1'),x=x,y=y+.28,z=depth,heading=heading,active=True,packSlots=5)
            if self._yard_layout and f['id'] in self._yard_layout['slots']:
                slot=self._yard_layout['slots'][f['id']]
                xy=local_point(self._yard_layout,slot['x'],slot['z'])
                sx,_,sz=self.xyz(xy,0.)
                display.update(x=sx,y=self._swap_yard['y']+.10,z=sz,heading=self._yard_layout['heading'],
                               yardSlot=slot['slot'])
            self._fac.append(display)
        for s in mine.get('segments',[]):self.segment_points[s['segment_id']]=s
        self._all_fac=list(self._fac);self._original_fac={f['id']:dict(f) for f in self._fac};self.set_resources({})
        self._vehicles=[];self.vehicle_model.replace([]);self._index={};self.path_cache={};self._selected='';self.changed.emit();self.vehiclesChanged.emit();self.selectionChanged.emit()

    def set_resources(self,scenario):
        shovels=[f['id'] for f in self._all_fac if 'shovel' in f['kind']];stations=[f['id'] for f in self._all_fac if f['kind']=='swap_station']
        active_shovels=set(scenario.get('published_active_shovel_ids') or scenario.get('active_shovel_ids') or list(scenario.get('service_baselines',{})) or shovels[:scenario.get('shovel_count',10)])
        active_stations=set(scenario.get('published_active_station_ids') or scenario.get('active_station_ids') or stations[:scenario.get('station_count',5)])
        for f in self._all_fac:
            f['active']=f['id'] in active_shovels if 'shovel' in f['kind'] else f['id'] in active_stations if f['kind']=='swap_station' else True
            f['packSlots']=int(scenario.get('battery_packs_per_station',5))
        self._motion=scenario.get('shovel_motion',{})
        self._motion_paths=[]
        from mine_editor import cut
        from terrain_model import road_elevation
        for fid,record in self._motion.items():
            road=self._moving_roads.get(record['road_id'])
            if not road:continue
            for move in record['moves']:
                lo,hi=sorted((move['from_fraction'],move['to_fraction']))
                arr=cut(road['points_m'],lo,hi)
                length=sum(math.dist(a,b) for a,b in zip(arr,arr[1:]))
                done=0.
                points=[]
                for idx,xy in enumerate(arr):
                    if idx:done+=math.dist(arr[idx-1],xy)
                    elev=road_elevation(road,lo+(hi-lo)*done/max(length,1e-9))
                    elev=self.height(xy) if elev is None else elev
                    x,y,z=self.xyz(xy,self.display_height(xy,elev))
                    points.append([x,y+.34,z])
                self._motion_paths.extend(dict(facility=fid,a=a,b=b) for a,b in zip(points,points[1:]))
        self.update_shovels(0.,reset=True)
        self.publish_facilities()

    def update_shovels(self,time_min,*,reset=False):
        from shovel_mobility import position
        delta=False;plans={}
        if not reset and not self._motion:
            return plans
        for facility in self._all_fac:
            if not facility['kind'].endswith('_shovel'):continue
            fid=facility['id']
            old=self._original_fac[fid]
            record=self._motion.get(fid)
            road=self._moving_roads.get(record['road_id']) if record else None
            if road:
                xy,height,metres,moving=position(record,road,time_min)
                height=self.height(xy) if height is None else height
                x,y,z=self.xyz(xy,self.display_height(xy,height))
                updates=dict(x=x,y=y+.28,z=z,displaced=metres,relocating=moving)
                plans[fid]=xy
            elif reset:
                updates=dict(x=old['x'],y=old['y'],z=old['z'],displaced=-1.,relocating=False)
            else:continue
            if any(facility.get(k)!=v for k,v in updates.items()):
                delta=True;facility.update(updates)
        if delta:
            self.publish_facilities()
        return plans

    def publish_facilities(self):
        self._fac=[dict(f) for f in self._all_fac if f['active'] or self._show_reserved or f.get('yardSlot')]
        self.changed.emit()

    def show_reserved(self,enabled):
        self._show_reserved=enabled;self.publish_facilities()

    def height_on_path(self,tr,xy,fallback):
        # Resolve height on the executed segments, rather than a nearby parallel bench.
        refs=tr.get('segment_ids',[]) if tr else []
        key=tuple(refs)
        if not key:return fallback
        if key not in self.path_cache:
            edges=[]
            for ref in refs:
                s=self.segment_points.get(ref)
                if not s:continue
                pts=s['points_m'];lengths=[math.dist(a,b) for a,b in zip(pts,pts[1:])];total=max(sum(lengths),1e-8);cum=0
                za=s.get('z_start_m');zb=s.get('z_end_m')
                if za is None or zb is None:za=self.height(pts[0]);zb=self.height(pts[-1])
                for a,b,L in zip(pts,pts[1:],lengths):
                    edges.append([*a,*b,za+(zb-za)*cum/total,za+(zb-za)*(cum+L)/total]);cum+=L
            arr=np.array(edges,dtype=float)
            self.path_cache[key]=(arr,cKDTree((arr[:,:2]+arr[:,2:4])/2)) if len(edges) else None
        cached=self.path_cache[key]
        if not cached:return fallback
        arr,tree=cached;_,idx=tree.query(xy,k=min(4,len(arr)));arr=arr[np.atleast_1d(idx)]
        d=arr[:,2:4]-arr[:,:2];t=np.clip(((np.asarray(xy)-arr[:,:2])*d).sum(axis=1)/np.maximum((d*d).sum(axis=1),1e-8),0,1)
        i=np.argmin(np.linalg.norm(np.asarray(xy)-(arr[:,:2]+t[:,None]*d),axis=1))
        return float(arr[i,4]+t[i]*(arr[i,5]-arr[i,4]))

    def update_vehicles(self,records):
        out=[];prepared=[];queues={}
        from swap_yard import local_point
        slots=self._yard_layout['slots'] if self._yard_layout else {}
        for r in records:
            xy=self.project(r['point'])
            height=r.get('height_m')
            if height is None:height=self.height_on_path(r.get('_trace'),xy,self.height(xy))
            prepared.append((r,xy,height))
        heights=[entry[2] for entry in prepared]
        if prepared and self._display_infill:
            heights=self._display_infill.apply(np.asarray([entry[1] for entry in prepared]),np.asarray(heights))[0]
        fac_by_id={f['id']:f for f in self._fac}
        for (r,xy,_),height in zip(prepared,heights):
            x,y,z=self.xyz(xy,height)
            slot=slots.get(r.get('location'))
            state=r.get('state')
            heading=r.get('heading',0)
            in_yard=False
            if slot and state in {'queue_swap','queue_swapping','swapping'}:
                waiting=state!='swapping'
                index=queues.get(slot['slot'],0)
                if waiting:queues[slot['slot']]=index+1
                if not waiting or index<2:
                    point=local_point(self._yard_layout,slot['x']+1.4,14.+index*11 if waiting else slot['z'])
                    x,_,z=self.xyz(point,0.)
                    y=self._swap_yard['y']+.115
                    heading=self._yard_layout['heading']+180
                    in_yard=True
            if r.get('state') in {'to_loader','loaded_haul','to_swap','returning'} and not r.get('single_lane'):
                angle=math.radians(r.get('heading',0));x-=math.cos(angle)*.6;z+=math.sin(angle)*.6
            item={k:v for k,v in r.items() if not k.startswith('_') and k!='point'}
            facility=fac_by_id.get(r.get('location'))
            if facility and state in ('loading','unloading','dumping'):
                # Staging offset is local to the rendered scene, not the logged position.
                heading=facility['heading']
                a=math.radians(heading)
                dx,dz=(-2.43,.36) if state=='loading' else (0,2.78)
                x=facility['x']+dx*math.cos(a)+dz*math.sin(a)
                z=facility['z']-dx*math.sin(a)+dz*math.cos(a)
                y=facility['y']-.233
                item['material']='coal' if facility['kind'].startswith('coal') else 'spoil'
            item.update(x=x,y=y+(.015 if in_yard else .27),z=z,heading=heading,inYard=in_yard)
            out.append(item)
        self._vehicles=out;self.vehicle_model.replace(out);self._index={v['id']:v for v in out};self.vehiclesChanged.emit()
        counts={}
        for v in out:
            info=counts.setdefault(v.get('location',''),dict(queue=0,service=0,inbound=0))
            state=v.get('state','')
            if state.startswith('queue_'):info['queue']+=1
            elif state in {'loading','unloading','dumping','swapping'}:info['service']+=1
            elif state in {'to_loader','loaded_haul','to_swap','returning'}:info['inbound']+=1
        self._facility_counts=counts
        if self._selected_facility:self.selectFacility(self._selected_facility['id'])
        if self._selected in self._index:self.picked.emit(dict(kind='矿卡',**self._index[self._selected]))

    def set_traffic(self, blocks, stations, time_s, *, incidents=(), passing=None):
        markers=[]
        for block, value in blocks.items():
            xy=self.project(value['point'])
            x,y,z=self.xyz(xy,self.display_height(xy,self.height(xy)))
            markers.append(dict(id=block,x=x,y=y+.7,z=z,inside=value['inside'],
                                direction=value['direction'],queue_ab=value['queue_ab'],queue_ba=value['queue_ba'],
                                caption=''))
        for rid,zone in (passing or {}).items():
            xy=self.project(zone['point'])
            x,y,z=self.xyz(xy,self.display_height(xy,self.height(xy)))
            markers.append(dict(id=rid,x=x,y=y+.75,z=z,incident=False,color='#196b63',caption=zone['label']))
        for incident in incidents:
            xy=self.project(incident['point'])
            x,y,z=self.xyz(xy,self.display_height(xy,self.height(xy)))
            markers.append(dict(id=incident['target'],x=x,y=y+.95,z=z,incident=True,
                                color='#a96916' if incident['kind']=='road_partial' else '#a33143',
                                caption=f"{incident['label']} · 剩 {incident['remaining_min']:.0f} min"))
        self._traffic_markers=markers
        self._traffic_stations={fid:dict(row,next_ready_min=(row['next_ready_s']-time_s)/60
                                         if row['next_ready_s'] is not None else -1)
                                for fid,row in stations.items()}
        self.trafficChanged.emit()

    @Slot(str)
    def selectVehicle(self,tid):
        self._selected=tid
        if tid:self._selected_facility=None;self.facilitySelectionChanged.emit()
        self.selectionChanged.emit()
        if tid in self._index:self.picked.emit(dict(kind='矿卡',**self._index[tid]))

    @Slot(str)
    def selectFacility(self,fid):
        f=next((f for f in self.mine['facilities'] if f['id']==fid),None) if self.mine else None
        if f:
            self._selected='';self.selectionChanged.emit()
            display=next((r for r in self._all_fac if r['id']==fid),{})
            self._selected_facility=dict(display,**self._facility_counts.get(fid,dict(queue=0,service=0,inbound=0)))
            if fid in self._traffic_stations:self._selected_facility.update(self._traffic_stations[fid])
            self.facilitySelectionChanged.emit();self.picked.emit(dict(kind='设施',**f))


class Mine3DView(QWidget):
    selected=Signal(dict)
    focusRequested=Signal()
    frameChanged=Signal()
    def __init__(self,parent=None):
        super().__init__(parent);layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        self.scene=SceneData();self.scene.picked.connect(self.selected);self.qml_errors=[]
        from equipment_geometry import EquipmentLibrary
        self.equipment=EquipmentLibrary()
        row=QHBoxLayout();row.setContentsMargins(10,5,10,5)
        row.addWidget(QLabel('视角'));self.preset=QComboBox()
        for label,mode in [('全景','overview'),('台阶近景','pit'),('坑内作业','bench'),('西侧边坡','repair'),('设施近景','facility'),('开放式换电场','yard'),('俯视','top'),('跟随车辆','follow')]:self.preset.addItem(label,mode)
        self.preset.currentIndexChanged.connect(lambda:self.camera(self.preset.currentData()));row.addWidget(self.preset)
        self.labels=QCheckBox('车辆编号');self.labels.setChecked(False);self.labels.toggled.connect(lambda v:self.quick.rootObject().setProperty('showLabels',v) if self.quick.rootObject() else None);row.addWidget(self.labels)
        self.reserved=QCheckBox('备用设施');self.reserved.toggled.connect(self.scene.show_reserved);row.addWidget(self.reserved)
        self.expand=QPushButton('展开三维');self.expand.clicked.connect(self.focusRequested);row.addWidget(self.expand)
        self.find_device=QPushButton('定位设备');self.find_device.setEnabled(False)
        self.find_device.setToolTip('按车辆编号或设施名称搜索，并打开对应近景。')
        self.find_device.clicked.connect(self.choose_device);row.addWidget(self.find_device)
        row.addWidget(QLabel('拖动'))
        self.nav_mode=QComboBox();self.nav_mode.addItem('平移','pan');self.nav_mode.addItem('旋转','rotate')
        self.nav_mode.setToolTip('左键按所选方式拖动；中键、右键或Shift左键始终平移')
        self.nav_mode.currentIndexChanged.connect(lambda:self.quick.rootObject().setProperty('navigationMode',self.nav_mode.currentData()) if self.quick.rootObject() else None)
        row.addWidget(self.nav_mode)
        appearance=QHBoxLayout();appearance.setContentsMargins(10,2,10,5)
        appearance.addWidget(QLabel('显示'))
        self.theme=QComboBox();self.theme.addItem('日间','day');self.theme.addItem('深色','night')
        self.theme.currentIndexChanged.connect(lambda:self.quick.rootObject().setProperty('dayMode',self.theme.currentData()=='day') if self.quick.rootObject() else None);appearance.addWidget(self.theme)
        self.color_mode=QComboBox();self.color_mode.addItem('载荷着色','load');self.color_mode.addItem('SOC着色','soc')
        self.color_mode.currentIndexChanged.connect(lambda:self.quick.rootObject().setProperty('socColors',self.color_mode.currentData()=='soc') if self.quick.rootObject() else None);appearance.addWidget(self.color_mode)
        self.quality=QComboBox();self.quality.addItem('精细画质',True);self.quality.addItem('流畅画质',False)
        self.quality.setToolTip('精细：岩土法线、接触阴影及近景细节；流畅：降低显示负担，计算与回放数据不变')
        self.quality.currentIndexChanged.connect(lambda:self.quick.rootObject().setProperty('highQuality',self.quality.currentData()) if self.quick.rootObject() else None);appearance.addWidget(self.quality)
        self.road_lines=QCheckBox('道路标线');self.road_lines.setToolTip('示意标线，仅改变显示，不定义车道或道路通行能力')
        self.road_lines.toggled.connect(lambda enabled:self.quick.rootObject().setProperty('showRoadLines',enabled) if self.quick.rootObject() else None);appearance.addWidget(self.road_lines)
        self.inspect=QCheckBox('设备检视');self.inspect.setToolTip('仅显示选中的设备，避免其他车辆遮挡；不改变节点、时间线、SOC或运行结果')
        self.inspect.toggled.connect(lambda enabled:self.quick.rootObject().setProperty('inspectEquipment',enabled) if self.quick.rootObject() else None);appearance.addWidget(self.inspect)
        self.effects=QCheckBox('浮尘');self.effects.setChecked(True)
        self.effects.toggled.connect(lambda b:self.quick.rootObject().setProperty('effects',b))
        appearance.addWidget(self.effects)
        appearance.addStretch()
        row.addStretch()
        self.layers=QPushButton('图层与画质');self.layers.setCheckable(True)
        panel=QWidget();panel.setLayout(appearance);panel.hide()
        self.layers.toggled.connect(panel.setVisible);row.addWidget(self.layers)
        layout.addLayout(row);layout.addWidget(panel);self.quick=QQuickWidget();self.quick.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.quick.rootContext().setContextProperty('mineScene',self.scene)
        self.quick.rootContext().setContextProperty('equipmentMeshes',self.equipment)
        self.quick.statusChanged.connect(self.check_status)
        base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
        self.quick.setSource(QUrl.fromLocalFile(str(base/'qml/MineScene.qml')));layout.addWidget(self.quick,1)
        root=self.quick.rootObject()
        if root:root.vehiclesInFrameChanged.connect(self.frameChanged)
        QApplication.instance().aboutToQuit.connect(self.release_scene)
        self.info=QLabel('左键旋转 · 右键平移 · 滚轮缩放 · 点击矿卡查看任务 | 情景高程示意，地形和车道外观不参与计算。');self.info.setWordWrap(True);self.info.setStyleSheet('padding:5px;color:#5d6d7e;font-size:9pt');layout.addWidget(self.info)
    def check_status(self,status):
        if status==QQuickWidget.Status.Error:
            self.qml_errors=[e.toString() for e in self.quick.errors()]
    def release_scene(self):
        # Dispose the QML scene before Python-owned shared meshes disappear.
        # This avoids invalid context-property bindings during shutdown.
        try:self.quick.setSource(QUrl())
        except RuntimeError:pass
    def load(self,mine):
        self.scene.load(mine);self.camera('overview')
        self.find_device.setEnabled(bool(self.scene._all_fac))
        if self.scene.terrain_stats.get('local_fill'):
            self.info.setText('左键按“拖动”模式操作 · 中/右键平移 · 滚轮缩放 | 局部地表显示修补，SOC、任务与计算结果不变。')
        else:self.info.setText('左键按“拖动”模式操作 · 中/右键平移 · 滚轮缩放 | 情景地形外观不参与计算。')
    def camera(self,mode):
        if mode in {'pit','bench','facility','repair','yard'}:self.scene.selectVehicle('')
        if mode=='yard':
            self.inspect.setChecked(False)
            self.scene._selected_facility=None;self.scene.facilitySelectionChanged.emit()
        root=self.quick.rootObject()
        if root:root.setProperty('cameraMode',mode);root.resetCamera(mode)
        if hasattr(self,'preset'):
            self.preset.blockSignals(True);self.preset.setCurrentIndex(self.preset.findData(mode));self.preset.blockSignals(False)
    def update_vehicles(self,records):self.scene.update_vehicles(records)

    def device_choices(self):
        vehicles={f'{v["id"]} · 矿卡':('vehicle',v['id']) for v in self.scene._vehicles}
        facilities={f'{f["id"]} · {f["label"]}'+('（备用）' if not f['active'] else ''):('facility',f['id'])
                    for f in self.scene._all_fac}
        return {**vehicles,**facilities}

    def choose_device(self):
        choices=self.device_choices()
        if not choices:return
        dialog=QInputDialog(self)
        dialog.setWindowTitle('定位三维设备')
        dialog.setLabelText('输入车辆编号或设施名称')
        dialog.setComboBoxItems(list(choices))
        dialog.setComboBoxEditable(True)
        dialog.setOkButtonText('打开近景')
        dialog.setCancelButtonText('取消')
        combo=dialog.findChild(QComboBox)
        if combo is not None:
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            combo.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            combo.lineEdit().selectAll()
        accepted=dialog.exec()==QDialog.DialogCode.Accepted
        value=dialog.textValue().strip()
        dialog.deleteLater()
        if not accepted:return
        target=choices.get(value)
        if target is None and value:
            hits=[record for label,record in choices.items() if value.casefold() in label.casefold()]
            if len(hits)==1:target=hits[0]
        if target is None:
            QMessageBox.information(self,'定位设备','请从列表选择一台车辆或一个设施。')
            return
        self.locate_device(*target)

    def locate_device(self,kind,identifier):
        if kind=='facility':
            facility=next((f for f in self.scene._all_fac if f['id']==identifier),None)
            if facility is None:return
            if not facility['active']:self.reserved.setChecked(True)
            self.scene.selectFacility(identifier)
            self.camera('facility')
            return
        truck=self.scene._index.get(identifier)
        if truck is None:return
        self.scene.selectVehicle(identifier)
        self.camera('follow')
        root=self.quick.rootObject()
        if root:
            root.setProperty('yaw',truck['heading']-36)
            root.setProperty('pitch',-20)
            root.setProperty('distance',5.7)

    def vehicles_in_frame(self):
        root=self.quick.rootObject()
        return int(root.property('vehiclesInFrame')) if root else 0

