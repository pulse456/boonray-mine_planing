"""DN145 visual speed reconstruction, independent of the scheduling engine."""
from math import ceil,sqrt
import numpy as np
from vehicle_conditions import physical_parameters, longitudinal_resistance, DEFAULT

# Comfortable operating limits for visualization, not measured OEM maxima.
ACCEL, BRAKE = .65, .90
LIMIT = DEFAULT['speed_kmh']/3.6

def motion(block, field, start_rest, end_rest):
    p=physical_parameters()
    loaded=field=='loadedv' or (field=='v' and '重' in block[0]['stage'])
    mass=1000*(p['curb_t']+(p['payload_ceiling_t'] if loaded else 0))
    power=p['power_kw']*1000/mass
    drag=.5*p['CdA_m2']*p['air_kg_m3']/mass
    bounds=np.cumsum([0.]+[r['d'] for r in block])
    # Retain each grade boundary. Sample the cubic B-spline on a uniform
    # spatial grid so tiny slices do not receive disproportionate weight.
    end=bounds[-1]
    grid=np.linspace(0,end,max(5,ceil(end/2)+1))
    x=np.unique(np.r_[grid,bounds])
    ids=np.searchsorted(bounds[1:-1],grid,side='right')
    ref=np.array([r[field]/3.6 for r in block])[ids]
    radius=min(18,len(grid)//2)
    u=np.abs(np.arange(-radius,radius+1)*2./radius)
    kernel=np.where(u<1,4-6*u*u+3*u**3,(2-u)**3)
    guide=np.convolve(np.pad(ref,radius,'edge'),kernel/kernel.sum(),'valid')
    v=np.clip(np.interp(x,grid,guide),0,LIMIT)
    if start_rest:v[0]=0
    if end_rest:v[-1]=0
    grade=np.array([longitudinal_resistance(r.get('g') or 0.,p['rolling']) for r in block])
    ds=np.diff(x)
    segments=np.searchsorted(bounds[1:-1],x[:-1],side='right')
    resist=grade[segments]
    # Also respect the time available on the displayed axis. When time was
    # apportioned by distance, the spatial bound alone makes starts too sharp.
    seconds=ds*np.array([60*r['dt']/r['d'] for r in block])[segments]
    # Ease the first and last two seconds of motion over a finite ramp.
    def ease(elapsed,limit):
        ramp=2.
        return limit*(elapsed**2/(2*ramp) if elapsed<ramp else elapsed-ramp/2)
    if start_rest:
        v[1:]=np.minimum(v[1:],[ease(t,ACCEL) for t in np.cumsum(seconds)])
    if end_rest:
        v[:-1]=np.minimum(v[:-1],[ease(t,BRAKE) for t in np.cumsum(seconds[::-1])[::-1]])
    # v²(s+ds) - v²(s) = 2*a*ds. Limit wheel power at the faster end.
    # On a steep climb above equilibrium speed the truck can also coast down.
    for i,d in enumerate(ds):
        cur=v[i]
        hi=min(v[i+1],sqrt(cur*cur+2*d*ACCEL))
        def possible(fast):
            return cur*cur+2*d*(power/max(fast,.1)-resist[i]-drag*fast*fast)
        if hi*hi>possible(max(cur,hi)):
            low=min(cur,sqrt(max(0.,possible(cur))))
            if low<cur:hi=min(hi,low)
            else:
                for _ in range(14):
                    mid=(low+hi)/2
                    if mid*mid<=possible(mid):low=mid
                    else:hi=mid
                hi=low
        available=power/max(cur,hi,.1)-resist[i]-drag*max(cur,hi)**2
        v[i+1]=min(hi,cur+seconds[i]*max(0.,min(ACCEL,available)))
    # Downhill reduces usable deceleration. Service brakes supplement regen.
    for i in reversed(range(len(ds))):
        decel=min(BRAKE,max(.25,1.25+resist[i]))
        v[i]=min(v[i],v[i+1]+seconds[i]*decel,sqrt(v[i+1]**2+2*ds[i]*decel))
    # Align with recorded slice boundaries. Neither clock nor distance is
    # recomputed from these illustrative speeds.
    indices=np.searchsorted(x,bounds)
    for i,r in enumerate(block):
        a,b=indices[i:i+2]
        r[field+'_trace']=list(zip(((x[a:b+1]-bounds[i])/r['d']).tolist(),(3.6*v[a:b+1]).tolist()))

def prepare(rows,through=False):
    for field in ('v','emptyv','loadedv'):
        if not any(r.get(field) is not None for r in rows):continue
        i=0
        while i<len(rows):
            r=rows[i]
            if r['stop'] or r['d']<=0 or r.get(field) is None:
                r[field+'_trace']=[(0,0),(1,0)] if r['stop'] else []
                i+=1
                continue
            j=i+1
            while j<len(rows) and not rows[j]['stop'] and rows[j]['stage']==r['stage'] and rows[j]['d']>0 and rows[j].get(field) is not None:
                j+=1
            motion(rows[i:j],field,i>0 or not through,j<len(rows) or not through)
            i=j
