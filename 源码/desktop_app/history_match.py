"""Direction-aware GPS matching against the loaded replay's roads and nodes."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush
import math

from scipy.spatial import cKDTree


MAX_GAP = 20
SEARCH_M = 35


@dataclass(frozen=True, slots=True)
class Edge:
    road: str
    direction: str
    start: str
    end: str
    points: tuple
    cumulative: tuple

    @property
    def length(self):
        return self.cumulative[-1]

    def xy(self,distance):
        for i,end in enumerate(self.cumulative[1:]):
            start=self.cumulative[i]
            if distance<=end or i==len(self.points)-2:
                a,b=self.points[i:i+2]
                fraction=min(1.,max(0.,(distance-start)/(end-start)))
                return (a[0]+(b[0]-a[0])*fraction,a[1]+(b[1]-a[1])*fraction)


@dataclass(frozen=True, slots=True)
class Match:
    edge: int
    station: float
    error: float
    cost: float


class RoadMatcher:
    def __init__(self,mine):
        self.origin=mine['metadata']['origin_lonlat']
        radius=mine['metadata']['earth_radius_m']
        self.yscale=math.radians(radius);self.xscale=self.yscale*math.cos(math.radians(self.origin[1]))
        roads={row['id']: row for row in mine['roads']}
        self.edges=[];self.graph=defaultdict(list);self.pieces=[];centers=[];half_widths=[]
        for row in mine['segments']:
            road=roads[row['road_id']]
            mode=row.get('direction') or road.get('direction') or road.get('direction_rule','both')
            if mode=='closed' or road.get('blocked'):
                continue
            vertices=[tuple(p) for p in row['points_m']]
            points=tuple(p for i,p in enumerate(vertices) if i==0 or p!=vertices[i-1])
            if len(points)<2:continue
            if mode not in {'both','both_assumed','ab','ba'}:
                raise ValueError('无法解释路段方向：'+str(mode))
            ends=str(row['from_node']),str(row['to_node'])
            for reverse,direction in ((False,'ab'),(True,'ba')):
                if mode not in ('both','both_assumed',direction):continue
                line=points[::-1] if reverse else points
                nodes=ends[::-1] if reverse else ends
                index=len(self.edges);stations=[0.]
                for a,b in zip(line,line[1:]):
                    dx,dy=b[0]-a[0],b[1]-a[1];length=math.hypot(dx,dy)
                    self.pieces.append((index,stations[-1],a,dx,dy,length))
                    centers.append(((a[0]+b[0])/2,(a[1]+b[1])/2));half_widths.append(length/2)
                    stations.append(stations[-1]+length)
                self.edges.append(Edge(row['road_id'],direction,*nodes,line,tuple(stations)))
                self.graph[nodes[0]].append(index)
        if not centers:raise ValueError('当前路网没有可用的有向路段')
        self.index=cKDTree(centers)
        self.search=SEARCH_M+max(half_widths)
        # Cache bound to this map, so switching revisions releases prior routes.
        self.shortest=lru_cache(maxsize=16000)(self._shortest)

    def xy(self,point):
        return ((point[0]-self.origin[0])*self.xscale,(point[1]-self.origin[1])*self.yscale)

    def ll(self,point):
        return self.origin[0]+point[0]/self.xscale,self.origin[1]+point[1]/self.yscale

    def candidates(self,xy,heading):
        best={}
        for i in self.index.query_ball_point(xy,self.search):
            index,offset,a,dx,dy,length=self.pieces[i]
            x,y=xy[0]-a[0],xy[1]-a[1]
            ratio=min(1.,max(0.,(x*dx+y*dy)/(length*length)))
            error=math.hypot(x-ratio*dx,y-ratio*dy)
            if error>SEARCH_M:continue
            cosine=(dx*heading[0]+dy*heading[1])/length if heading else 1.
            if cosine<-.25:continue
            point=Match(index,offset+ratio*length,error,error+(1-cosine)*12)
            if index not in best or point.cost<best[index].cost:best[index]=point
        return sorted(best.values(),key=lambda point: (point.cost,point.edge))[:5]

    def _shortest(self,start,end,limit):
        costs={start:0.};parent={};queue=[(0.,start)]
        while queue:
            cost,node=heappop(queue)
            if cost!=costs[node]:continue
            if node==end:
                walk=[]
                while node!=start:
                    edge=parent[node];walk.append(edge);node=self.edges[edge].start
                return tuple(reversed(walk))
            for index in self.graph[node]:
                edge=self.edges[index];length=cost+edge.length
                if length<=limit and length<costs.get(edge.end,math.inf):
                    costs[edge.end]=length;parent[edge.end]=index;heappush(queue,(length,edge.end))
        return None

    def transition(self,a,b,limit):
        ea,eb=self.edges[a.edge],self.edges[b.edge]
        if a.edge==b.edge and b.station>=a.station:
            parts=((a.edge,a.station,b.station),)
        else:
            middle=self.shortest(ea.end,eb.start,limit)
            if middle is None:return None
            parts=((a.edge,a.station,ea.length),*((idx,0.,self.edges[idx].length) for idx in middle),
                   (b.edge,0.,b.station))
        distance=sum(end-start for _,start,end in parts)
        return (parts,distance) if distance<=limit else None

    def trace(self,samples):
        """Minimize distance, heading and path-continuity costs in each observed run."""
        xy=[self.xy(sample.point) for sample in samples]
        layers=[];linked=[]
        for i,sample in enumerate(samples):
            a,b=max(0,i-1),min(len(samples)-1,i+1)
            vx,vy=xy[b][0]-xy[a][0],xy[b][1]-xy[a][1]
            norm=math.hypot(vx,vy)
            moving=sample.speed is not None and sample.speed>.3
            heading=(vx/norm,vy/norm) if moving and norm>2 and samples[b].t-samples[a].t<=2*MAX_GAP else None
            # Stationary observations stay at their measured locations.
            candidates=self.candidates(xy[i],heading) if moving else []
            nodes=[None,*candidates]
            direct=math.dist(xy[i-1],xy[i]) if i else 0.
            dt=sample.t-samples[i-1].t if i else 0.
            limit=int(min(600,max(50,direct*3+15),dt*25+15))
            layer=[]
            for node in nodes:
                emission=node.cost if node else (32. if moving else 0.)
                if not i or dt>MAX_GAP:
                    if i:
                        best=min(range(len(layers[-1])),key=lambda j:layers[-1][j][1])
                        layer.append((node,layers[-1][best][1]+emission,best,None))
                    else:layer.append((node,emission,None,None))
                    continue
                options=[]
                for k,(old,cost,*_) in enumerate(layers[-1]):
                    if not old or not node:
                        options.append((cost+(6. if bool(old)!=bool(node) else 0.),k,None))
                        continue
                    path=self.transition(old,node,limit)
                    if path:options.append((cost+abs(path[1]-direct)*.15,k,path))
                if options:
                    cost,parent,path=min(options,key=lambda item:item[0])
                    layer.append((node,cost+emission,parent,path))
            layers.append(layer)
        chosen=[None]*len(samples);links=[None]*len(samples)
        j=min(range(len(layers[-1])),key=lambda k:layers[-1][k][1])
        for i in range(len(samples)-1,-1,-1):
            chosen[i],_,j,links[i]=layers[i][j]
        return chosen,links
