"""Place the five co-located swap bays within an open 3D equipment yard."""
from math import atan2, degrees, dist


def layout(mine):
    roads={r['id']:r for r in mine['roads']}
    facilities=sorted((f for f in mine['facilities'] if f['type']=='swap_station' and '_P' not in f['id']),
                      key=lambda f:f['id'])
    if len(facilities)!=5 or len({f.get('road_id') for f in facilities})!=1:
        return None
    road=roads.get(facilities[0].get('road_id'))
    if not road or max(dist(a['xy'],b['xy']) for a in facilities for b in facilities)>100:
        return None
    p,q=facilities[0]['xy'],facilities[-1]['xy']
    length=dist(p,q)
    if length<10:
        return None
    ux,uy=(q[0]-p[0])/length,(q[1]-p[1])/length
    mx,my=(sum(f['xy'][i] for f in facilities)/5 for i in (0,1))
    nearby=[point for other in roads.values() if other is not road for point in other.get('points_m',())
            if abs(point[0]-mx)<180 and abs(point[1]-my)<180]

    def clearance(sign):
        center=(mx+sign*56*uy,my-sign*56*ux)
        return min((dist(center,x) for x in nearby),default=180)

    if clearance(-1)>clearance(1):
        ux,uy=-ux,-uy
    vx,vy=uy,-ux
    center=[mx+56*vx,my+56*vy]
    elevations=[f['z_m'] for f in facilities if f.get('z_m') is not None]
    if not elevations:
        return None
    elevation=sum(elevations)/len(elevations)
    slots={f['id']:dict(slot=i+1,x=i*28-56,z=-5.) for i,f in enumerate(facilities)}
    connectors=[]
    for lane_x in (-62.3,62.3):
        lane_z=-32.5
        start=[center[0]+lane_x*ux+lane_z*vx,center[1]+lane_x*uy+lane_z*vy]
        options=[]
        for a,b in zip(road['points_m'],road['points_m'][1:]):
            dx=b[0]-a[0];dy=b[1]-a[1]
            length2=dx*dx+dy*dy
            if not length2:continue
            fraction=min(1.,max(0.,((start[0]-a[0])*dx+(start[1]-a[1])*dy)/length2))
            point=(a[0]+fraction*dx,a[1]+fraction*dy)
            options.append((dist(start,point),point))
        if options:
            _,(px,py)=min(options)
            offx=px-center[0];offy=py-center[1]
            connectors.append(dict(x1=lane_x*.1,z1=lane_z*.1,x2=(offx*ux+offy*uy)*.1,z2=(offx*vx+offy*vy)*.1))
    return dict(center=center,z_m=elevation,heading=degrees(atan2(uy,ux)),slots=slots,
                u=(ux,uy),v=(vx,vy),width_m=151.,depth_m=77.,connectors=connectors)


def local_point(yard,x,z):
    return [yard['center'][i]+x*yard['u'][i]+z*yard['v'][i] for i in (0,1)]
