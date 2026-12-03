"""Explicit topology and length-scaled transferred queries, isolated from legacy caches."""
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass
import heapq,json,math

@dataclass
class Route:
    from_id:str;to_id:str;truck_type:str;payload_state:str
    travel_time_min:float;soc_delta_pct:float;distance_m:float
    points:list;segment_ids:list;source_distance_m:dict
    base_travel_time_min:float|None=None
    road_delay_min:float=0.;road_overlap_equivalent:float=0.;road_congestion_factor:float=1.

def haversine_m(a,b):
    p1,p2=map(math.radians,[a[1],b[1]]);dp=p2-p1;dl=math.radians(b[0]-a[0])
    return 12742017.6*math.asin(min(1,math.sqrt(math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2)))

class RealRouteNetwork:
    def __init__(self,task_root=None,table=None):
        w=Path(__file__).resolve().parent if task_root is None else Path(task_root).resolve().parent
        self.mine=json.loads((w/'model/mine.json').read_text(encoding='utf-8'))
        self.segments=self.mine['segments'];self.facilities={f['id']:f for f in self.mine['facilities']}
        self.resource_nodes={k:f['node_id'] for k,f in self.facilities.items()};self.nodes={}
        for s in self.segments:
            self.nodes[s['from_node']]=tuple(s['geometry_lonlat'][0]);self.nodes[s['to_node']]=tuple(s['geometry_lonlat'][-1])
        xs=[p[0] for p in self.nodes.values()];ys=[p[1] for p in self.nodes.values()]
        self.bounds={'min_x':min(xs),'max_x':max(xs),'min_y':min(ys),'max_y':max(ys)}
        self.route_cache={};self.trees={};self.adj=defaultdict(list);self.connector_radius_m=0
        self.table_path=Path(table or w/'model/query_joint_shrinkage_100.json')
        data=json.loads(self.table_path.read_text(encoding='utf-8'));self.metadata=data['metadata']
        lookup={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in data['rows']}
        for s in self.segments:
            for di,u,v,pts in [('ab',s['from_node'],s['to_node'],s['geometry_lonlat']),('ba',s['to_node'],s['from_node'],list(reversed(s['geometry_lonlat'])))]:
                for typ in ['dn145','dn105']:
                    for payload in ['empty','loaded']:
                        row=lookup[(s['segment_id'],di,typ,payload)]
                        self.adj[(typ,payload,u)].append((v,row['travel_time_min'],row['soc_delta_pct'],s['distance_m'],s['segment_id'],pts,row['source']))
        self.resource_topology_connector_count=0
    def bind_resources(self,layout=None):return dict(self.resource_nodes)
    def nearest_node(self,x,y):return min(self.nodes,key=lambda k:haversine_m(self.nodes[k],(x,y)))
    def shortest_route(self,from_id,to_id,truck_type,payload_state):
        key=(from_id,to_id,truck_type,payload_state)
        if key in self.route_cache:return self.route_cache[key]
        source=self.resource_nodes.get(from_id,from_id);target=self.resource_nodes.get(to_id,to_id)
        if source not in self.nodes or target not in self.nodes:raise ValueError(f'Unknown route endpoint: {from_id}, {to_id}')
        tk=(source,truck_type,payload_state)
        if tk not in self.trees:
            dist={source:0.};prev={};q=[(0.,source)]
            while q:
                d,u=heapq.heappop(q)
                if d>dist.get(u,float('inf'))+1e-10:continue
                for e in self.adj[(truck_type,payload_state,u)]:
                    v=e[0];nd=d+e[1]
                    if nd+1e-10<dist.get(v,float('inf')):dist[v]=nd;prev[v]=(u,e);heapq.heappush(q,(nd,v))
            self.trees[tk]=(dist,prev)
        dist,prev=self.trees[tk]
        if target not in dist:raise ValueError(f'Unreachable route {from_id}->{to_id}')
        edges=[];cur=target
        while cur!=source:u,e=prev[cur];edges.append(e);cur=u
        edges.reverse();points=[];sources=defaultdict(float)
        for e in edges:points.extend(e[5] if not points else e[5][1:]);sources[e[6]]+=e[3]
        if not points:points=[self.nodes[source]]
        out=Route(from_id,to_id,truck_type,payload_state,sum(e[1] for e in edges),sum(e[2] for e in edges),sum(e[3] for e in edges),points,[e[4] for e in edges],dict(sources))
        self.route_cache[key]=out;return out
    def route_candidates(self,from_id,to_id,truck_type,payload_state,k=3):return (self.shortest_route(from_id,to_id,truck_type,payload_state),)
