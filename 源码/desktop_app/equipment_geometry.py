"""Shared, original illustrative meshes. No surveyed/manufacturer CAD is implied.

The geometry is a read-only rendering resource, never a simulation input.
Tyre lugs, track shoes and bed panels are batched into meshes, rather than
creating a QML Model for every tread block on every vehicle.
"""
import math
import numpy as np
from PySide6.QtCore import QObject,Property,QByteArray
from PySide6.QtGui import QVector3D
from PySide6.QtQuick3D import QQuick3DGeometry

class Builder:
    def __init__(self):self.tri=[];self.uv=[];self.colors=[];self.color=[1,1,1,1]
    def face(self,points,hint=None):
        p=np.array(points,dtype=float)
        if hint is not None and np.dot(np.cross(p[1]-p[0],p[2]-p[0]),hint)<0:p=p[::-1]
        for i in range(1,len(p)-1):
            t=np.array([p[0],p[i],p[i+1]]);self.tri.append(t);self.colors.append(list(self.color))
            # Use the two most expansive axes, retaining UVs on all six sides.
            extent=np.ptp(t,axis=0);axes=np.argsort(extent)[-2:]
            self.uv.append(t[:,axes])
    def box(self,size,center=(0,0,0),rotation=(0,0,0)):
        w,h,d=np.array(size)/2
        p=np.array([[-w,-h,-d],[w,-h,-d],[w,h,-d],[-w,h,-d],[-w,-h,d],[w,-h,d],[w,h,d],[-w,h,d]])
        x,y,z=map(math.radians,rotation)
        rx=np.array([[1,0,0],[0,math.cos(x),-math.sin(x)],[0,math.sin(x),math.cos(x)]])
        ry=np.array([[math.cos(y),0,math.sin(y)],[0,1,0],[-math.sin(y),0,math.cos(y)]])
        rz=np.array([[math.cos(z),-math.sin(z),0],[math.sin(z),math.cos(z),0],[0,0,1]])
        mat=rz@ry@rx;p=p@mat.T+center
        for ids,n in [([0,3,2,1],[0,0,-1]),([4,5,6,7],[0,0,1]),([0,4,7,3],[-1,0,0]),([1,2,6,5],[1,0,0]),([0,1,5,4],[0,-1,0]),([3,7,6,2],[0,1,0])]:self.face(p[ids],mat@np.array(n))
    def extrude(self,profile,lo,hi,axis=1):
        # profile is given in the two remaining axes.
        axes=[i for i in range(3) if i!=axis]
        a=np.zeros((len(profile),3));b=a.copy();a[:,axes]=profile;b[:,axes]=profile;a[:,axis]=lo;b[:,axis]=hi
        hint=np.eye(3)[axis];self.face(a,-hint);self.face(b,hint)
        middle=np.array(profile).mean(axis=0)
        for i in range(len(profile)):
            j=(i+1)%len(profile);n=np.zeros(3);n[axes]=(np.array(profile[i])+profile[j])/2-middle
            self.face([a[i],a[j],b[j],b[i]],n)

    def add(self,other,scale=(1,1,1),offset=(0,0,0)):
        self.tri.extend(vertices*scale+offset for vertices in other.tri)
        self.uv.extend(other.uv)
        self.colors.extend(other.colors)

class Geometry(QQuick3DGeometry):
    def __init__(self,b,parent=None):
        super().__init__()
        p=np.asarray(b.tri,np.float32);uv=np.asarray(b.uv,np.float32)
        n=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]);n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-8)
        e1=p[:,1]-p[:,0];e2=p[:,2]-p[:,0];d1=uv[:,1]-uv[:,0];d2=uv[:,2]-uv[:,0]
        det=d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0];den=np.where(np.abs(det)<1e-8,1,det)
        t=(e1*d2[:,1,None]-e2*d1[:,1,None])/den[:,None]
        t-=n*(n*t).sum(axis=1)[:,None];t/=np.maximum(np.linalg.norm(t,axis=1,keepdims=True),1e-8)
        binormal=np.cross(n,t)
        v=np.c_[p.reshape(-1,3),np.repeat(n,3,axis=0),uv.reshape(-1,2),np.repeat(t,3,axis=0),np.repeat(binormal,3,axis=0),np.repeat(b.colors,3,axis=0)].astype(np.float32)
        self.setStride(72);self.setVertexData(QByteArray(v.tobytes()))
        sem=QQuick3DGeometry.Attribute.Semantic;typ=QQuick3DGeometry.Attribute.ComponentType.F32Type
        for attr,offset in [(sem.PositionSemantic,0),(sem.NormalSemantic,12),(sem.TexCoord0Semantic,24),(sem.TangentSemantic,32),(sem.BinormalSemantic,44),(sem.ColorSemantic,56)]:self.addAttribute(attr,offset,typ)
        self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
        self.setBounds(QVector3D(*p.reshape(-1,3).min(axis=0)),QVector3D(*p.reshape(-1,3).max(axis=0)));self.update()
        self.triangles=len(p)

def chamfer_box():
    b=Builder();c=.075
    b.extrude([(-.5+c,-.5),(.5-c,-.5),(.5,-.5+c),(.5,.5-c),(.5-c,.5),(-.5+c,.5),(-.5,.5-c),(-.5,-.5+c)],-.5,.5)
    return b

def tyre():
    b=Builder();profile=[(-.58,.48),(-.60,.8),(-.49,1),(-.32,1.075),(.32,1.075),(.49,1),(.60,.8),(.58,.48)]
    for j in range(len(profile)):
        k=(j+1)%len(profile)
        for i in range(48):
            a=i*2*math.pi/48;c=(i+1)*2*math.pi/48
            def point(idx,t):x,r=profile[idx];return (x,r*math.cos(t),r*math.sin(t))
            p=[point(j,a),point(j,c),point(k,c),point(k,a)]
            xm,rm=np.mean([profile[j],profile[k]],axis=0);dx=profile[k][0]-profile[j][0];dr=profile[k][1]-profile[j][1]
            b.face(p,[dr,-dx*math.cos((a+c)/2),-dx*math.sin((a+c)/2)])
    # Two alternating, diagonal rows of raised haul-road tread blocks.
    for i in range(32):
        angle=i*360/32;r=math.radians(angle)
        for side in [-1,1]:b.box((.52,.105,.22),(side*.25,1.085*math.cos(r),1.085*math.sin(r)),(angle,0,side*22))
    return b

def track():
    b=Builder();profile=[]
    for center,start in [(-1.45,90),(1.45,-90)]:
        for angle in np.linspace(start,start+180,13):
            a=math.radians(angle);profile.append((.6+.56*math.sin(a),center+.56*math.cos(a)))
    b.extrude(profile,-.48,.48,axis=0)
    for z in np.linspace(-1.45,1.45,13):
        for y in [.04,1.16]:b.box((1.04,.1,.2),(0,y,z))
    for c in [-1.45,1.45]:
        for angle in np.linspace(-90,90,8):
            a=math.radians(angle);sgn=-1 if c<0 else 1
            b.box((1.04,.1,.21),(0,.6+.61*math.sin(a),c+sgn*.61*math.cos(a)),(90-sgn*angle,0,0))
    return b

def bed():
    b=Builder()
    outer=[(-2.65,3.5,-3.65),(2.65,3.5,-3.65),(2.55,3.5,1.05),(-2.55,3.5,1.05)]
    lower=[(-2.06,2.05,-3.25),(2.06,2.05,-3.25),(2.06,2.05,.65),(-2.06,2.05,.65)]
    inner=[(-2.44,3.5,-3.45),(2.44,3.5,-3.45),(2.34,3.5,.88),(-2.34,3.5,.88)]
    floor=[(-1.96,2.28,-3.12),(1.96,2.28,-3.12),(1.96,2.28,.52),(-1.96,2.28,.52)]
    b.face(lower,[0,-1,0]);b.face(floor,[0,1,0])
    for i in range(4):
        j=(i+1)%4;n=np.array(outer[i])+outer[j];n[1]=0
        b.face([outer[i],outer[j],lower[j],lower[i]],n)
        b.face([inner[i],floor[i],floor[j],inner[j]],-n)
        b.face([outer[i],inner[i],inner[j],outer[j]],[0,1,0])
    b.box((5.35,.13,2.25),(0,3.66,1.94))
    return b

def load():
    b=Builder();rng=np.random.default_rng(145);xs=np.linspace(-2.05,2.05,20);zs=np.linspace(-3.17,.65,22)
    heights=rng.uniform(-.10,.11,(len(xs),len(zs)))
    def point(i,j):
        u=i/(len(xs)-1);v=j/(len(zs)-1)
        y=2.48+1.13*(max(0,math.sin(math.pi*u)*math.sin(math.pi*v))**.65)+heights[i,j]
        return [xs[i],y,zs[j]]
    for i in range(len(xs)-1):
        for j in range(len(zs)-1):
            p=[point(i,j),point(i+1,j),point(i+1,j+1),point(i,j+1)];b.face([p[0],p[1],p[2]],[0,1,0]);b.face([p[0],p[2],p[3]],[0,1,0])
    return b

def bucket():
    b=Builder()
    # The open dipper has side cheeks, a curved heel, cutting edge and teeth.
    profile=[(0,-.95),(.1,.75),(.5,1.28),(1.5,.9),(1.85,-.85)]
    for sign in [-1,1]:
        b.extrude(profile,sign*1.15-.085,sign*1.15+.085,axis=0)
    for i in [0,3,4]:
        j=(i+1)%len(profile);a=profile[i];c=profile[j]
        b.face([(-1.15,*a),(1.15,*a),(1.15,*c),(-1.15,*c)])
    b.box((2.6,.14,.25),(0,.14,.83))
    for x in np.linspace(-1.1,1.1,6):b.box((.22,.22,.65),(x,.07,1.34),(8,0,0))
    return b

def ring():
    b=Builder()
    for i in range(96):
        a=i*2*math.pi/96;c=(i+1)*2*math.pi/96
        b.face([(r*math.cos(t),0,r*math.sin(t)) for r,t in [(2.65,a),(2.72,a),(2.72,c),(2.65,c)]],[0,1,0])
    return b

TRUCK_AXLES=(-3.15,-1.02,3.32)


def truck_body(detailed):
    """Original visual approximation of the rigid three-axle 145-class truck."""
    b=Builder()
    graphite=[.14,.18,.21,1]; ivory=[.83,.86,.83,1]; steel=[.42,.49,.50,1]
    blue=[.12,.30,.39,1]; glass=[.075,.22,.31,1]; amber=[.92,.60,.17,1]
    b.color=graphite
    b.box((3.45,.58,9.65),(0,1.28,.16))
    b.box((4.52,.48,.52),(0,1.52,4.86))
    for z in TRUCK_AXLES:
        b.box((4.04,.30,.35),(0,1.02,z))
    b.color=ivory

    b.extrude([(2.10,2.95),(2.10,4.55),(2.55,4.94),(4.03,4.94),(4.49,4.23),(4.49,2.95)],-2.23,-.36,axis=0)
    b.box((2.45,1.3,2.08),(.93,2.6,3.65))
    b.box((4.57,.18,1.45),(0,2.09,3.65))
    b.color=graphite;b.box((2.26,.88,.12),(.98,2.55,4.72))
    b.color=glass
    b.face([(-2.06,2.81,4.949),(-.54,2.81,4.949),(-.54,3.84,4.949),(-2.06,3.84,4.949)],[0,0,1])
    b.face([(-2.237,2.78,3.16),(-2.237,2.78,4.33),(-2.237,3.78,4.22),(-2.237,3.78,3.16)],[-1,0,0])
    b.color=blue;b.box((2.67,.37,1.92),(.87,3.48,3.47))
    b.color=[.96,.94,.76,1]
    for x in (-1.63,1.75):
        b.box((.62,.2,.06),(x,1.61,5.14))
    b.color=[.72,.14,.08,1]
    for x in (-1.52,1.52):
        b.box((.41,.17,.09),(x,1.52,-4.69))
    if detailed:
        b.color=graphite
        b.box((.07,1.16,.035),(-1.31,3.29,4.965))
        for y in np.linspace(2.22,2.87,6):
            b.color=steel;b.box((2.06,.027,.08),(.98,y,4.79))
        for x in (-1,1):
            b.color=steel
            b.box((.23,.20,1.92),(x*2.29,1.84,3.82))
            for j in range(3):b.box((.22,.10,.40),(x*(2.14+j*.12),.62+j*.35,4.38))
            b.color=blue
            b.box((.18,.51,2.15),(x*2.14,1.63,1.17))
            b.color=amber
            for j in range(3):b.box((.052,.11,.19),(x*2.39,2.15,-3.5+j*1.23))
            for z in (3.0,4.45):b.box((.055,.61,.055),(x*2.31,2.40,z))
            b.box((.055,.055,1.5),(x*2.31,2.69,3.72))
        b.color=graphite
        for x,z in ((-1.57,4.12),(1.86,3.23),(-1.75,-4.28),(1.75,-4.28)):
            b.box((.26,.16,.24),(x,4.10 if z>0 and x<0 else 2.2,z))
        b.color=amber;b.box((.22,.14,.22),(-1.47,4.18,3.24))
    treads=tyre() if detailed else None
    if treads is not None:
        treads.colors=[[.095,.105,.11,1]]*len(treads.tri)
    for x in (-2.00,2.00):
        for z in TRUCK_AXLES:
            if treads is not None:
                b.add(treads,(.74,.92,.92),(x,1.01,z))
            else:
                profile=[(1.01+.99*math.cos(a),z+.99*math.sin(a)) for a in np.linspace(0,2*math.pi,16,endpoint=False)]
                b.color=graphite;b.extrude(profile,x-.45,x+.45,axis=0)
            profile=[(1.01+.52*math.cos(a),z+.52*math.sin(a))
                     for a in np.linspace(0,2*math.pi,24 if detailed else 12,endpoint=False)]
            b.color=steel;b.extrude(profile,x-.45,x+.45,axis=0)
            if detailed:
                outward=1 if x>0 else -1
                b.color=graphite
                b.box((.12,.40,.40),(x+outward*.45,1.01,z))
                b.color=ivory
                for angle in np.linspace(0,2*math.pi,8,endpoint=False):
                    b.box((.045,.065,.065),(x+outward*.46,1.01+.36*math.cos(angle),z+.36*math.sin(angle)))
    return b

def shovel_lod():
    b=Builder();b.color=[.17,.20,.19,1]
    for x in [-1.65,1.65]:b.box((.95,1.1,4),(x,.6,0))
    b.color=[.82,.64,.27,1];b.box((4.3,2,3.45),(0,2.32,-.85));b.box((1.65,1.55,1.75),(-1.8,2.8,1.2))
    b.box((.4,8, .4),(0,5.1,3.55),(40,0,0))
    b.color=[.22,.28,.29,1];b.box((1.3,1.1,.06),(-1.8,3.02,2.1));b.box((2.4,1.8,2.1),(0,2.4,8))
    return b

def station_body(detailed):
    """Modular swap bay with an adjacent rack and overhead exchange mechanism."""
    b=Builder()
    blue=[.12,.34,.51,1]; deep=[.09,.23,.33,1]; white=[.84,.88,.89,1]
    concrete=[.47,.47,.43,1]; alloy=[.35,.41,.44,1]; yellow=[.97,.66,.12,1]
    b.color=concrete;b.box((12.5,.14,23.52),(0,.01,0))
    b.color=blue;b.box((12.5,.46,15.6),(0,6.24,0))
    for z in (-7.5,0,7.5):
        for x in (-5.82,5.82):
            b.color=deep;b.box((.25,5.97,.3),(x,3.01,z))
        b.color=white;b.box((12,.36,.32),(0,5.85,z))
    b.color=white;b.box((.16,4.6,14.0),(-5.9,2.56,0))
    b.color=blue;b.box((.21,.53,15),(-5.92,.42,0))
    b.color=alloy;b.box((4.1,.20,13.8),(-3.88,.24,0))
    b.color=white
    for z in (-5.5,-2.75,0,2.75,5.5):
        b.box((2.60,2.52,2.12),(-4.22,1.65,z))
    b.color=yellow
    for x in (-2.14,4.65):
        b.box((.09,.02,22.7),(x,.102,0))
    if detailed:
        b.color=alloy
        for x in (-1.65,3.94):b.box((.24,.28,14.5),(x,5.49,0))
        b.color=yellow;b.box((6.3,.27,.66),(1.15,5.18,.82))
        b.color=deep;b.box((1.16,.55,1.13),(.84,4.82,.82))
        b.color=alloy;b.box((.22,.86,.23),(.84,4.27,.82));b.box((1.82,.25,1.18),(.84,3.85,.82))
        for x in (.02,1.66):b.box((.22,.40,.31),(x,3.60,.82))
        for z in (-5.5,-2.75,0,2.75,5.5):
            b.color=deep;b.box((.05,1.65,1.53),(-2.895,1.56,z))
            b.color=alloy
            for level in np.linspace(.91,1.68,6):b.box((.07,.035,1.10),(-2.855,level,z))
        b.color=alloy
        for j in range(7):b.box((1.12,.09,.39),(-4.25,.20+j*.17,9.36-j*.37))
        b.color=yellow
        for x in (-4.86,-3.64):
            b.box((.07,.075,2.6),(x,1.43,8.29),(25,0,0))
            for z,y in ((9.37,.47),(8.25,.79),(7.25,1.11)):b.box((.08,.66,.08),(x,y,z))
        for x in (-5.28,5.28):
            for z in (-8.15,8.15):b.box((.21,1.12,.21),(x,.61,z))
        b.color=white
        for z in (-1.5,1.5):b.box((4.3,.014,.07),(1.23,.1,z))
        b.color=blue
        for z in np.linspace(-7.55,7.55,19):b.box((12.44,.071,.075),(0,6.504,z))
    return b

class EquipmentLibrary(QObject):
    def __init__(self,parent=None):
        super().__init__(parent);self.items={};self.stats={}
        builders=[('tipBox',bed),('box',chamfer_box),('crawler',track),('load',load),('bucket',bucket),('ring',ring),
                  ('truckLod',lambda:truck_body(False)),('truckDetail',lambda:truck_body(True)),('shovelLod',shovel_lod),
                  ('stationLod',lambda:station_body(False)),('stationDetail',lambda:station_body(True))]
        for name,fn in builders:
            g=Geometry(fn(),self);self.items[name]=g;self.stats[name]=g.triangles
    box=Property(QObject,lambda s:s.items['box'],constant=True)
    crawler=Property(QObject,lambda s:s.items['crawler'],constant=True)
    tipBox=Property(QObject,lambda s:s.items['tipBox'],constant=True)
    load=Property(QObject,lambda s:s.items['load'],constant=True)
    bucket=Property(QObject,lambda s:s.items['bucket'],constant=True)
    ring=Property(QObject,lambda s:s.items['ring'],constant=True)
    truckLod=Property(QObject,lambda s:s.items['truckLod'],constant=True)
    truckDetail=Property(QObject,lambda s:s.items['truckDetail'],constant=True)
    shovelLod=Property(QObject,lambda s:s.items['shovelLod'],constant=True)
    stationLod=Property(QObject,lambda s:s.items['stationLod'],constant=True)
    stationDetail=Property(QObject,lambda s:s.items['stationDetail'],constant=True)
