"""Apply published road properties to the V5 traffic simulation."""
import gzip
import json
import math
from collections import Counter, defaultdict
from dataclasses import asdict

from core import read, sha
from road_traffic import policy
from terrain_model import road_elevation

from frozen_network import Network, PARAM, Road
from return_guard import GuardedRun, SAFETY
from traffic_followup import HOLD_LIMIT, OPPOSITE_LIMIT, PLATOON_CAP


QUERY = 'query_joint_shrinkage_100.json'


class ConfiguredNetwork(Network):
    def __init__(self, folder, original_folder):
        self.mine = read(folder/'mine.json')
        self.source_sha = {name: sha(original_folder/name) for name in ('mine.json',QUERY)}
        self.project_sha = {name: sha(folder/name) for name in ('mine.json',QUERY)}
        original = {f['id']: f['type'] for f in read(original_folder/'mine.json')['facilities']}
        self.fac = {f['id']:f for f in self.mine['facilities'] if original.get(f['id'])==f['type']}
        if self.fac.keys()!=original.keys():
            raise ValueError('自定义交通需要保留示例矿场配套的电铲、卸载、换电和停车设施。')
        self.node_fac = {f['node_id']: f for f in self.fac.values()}
        self.mode = 'configured'
        self.edges, self.roads, self.blocks = {}, [], {}
        self.adj, self.path_cache, self.motion_cache = defaultdict(list), {}, {}
        by_road, degree = defaultdict(list), Counter()
        for s in self.mine['segments']:
            by_road[s['road_id']].append(s)
            degree.update((s['from_node'],s['to_node']))
        self.junctions = {key for key,n in sorted(degree.items(),key=lambda item:(-item[1],item[0]))[:5] if n>=3}
        times = {(row['segment_id'],row['direction'],row['payload_state']):row['travel_time_min']*60
                 for row in read(folder/QUERY)['rows'] if row['truck_type']=='dn145'}
        for road in self.mine['roads']:
            direction = road.get('direction','closed' if road.get('blocked') else 'both')
            if direction == 'closed':
                continue
            p = policy(road)
            rid, length = road['id'],road['length_m']
            start, end = (round(p[k],12) for k in ('start_fraction','end_fraction'))
            cuts = {0.:road['from'],1.:road['to']}
            segments = by_road[rid]
            for seg in segments:
                for field,node in (('fraction_start',seg['from_node']),('fraction_end',seg['to_node'])):
                    if node in self.node_fac or degree[node]>=3:
                        cuts[round(seg[field],12)] = node
            if p['mode']!='ordinary':
                cuts.setdefault(start,rid+':TRAFFIC_START')
                cuts.setdefault(end,rid+':TRAFFIC_END')
            for index,(a,b) in enumerate(zip(sorted(cuts),sorted(cuts)[1:])):
                distance = (b-a)*length
                za,zb = road_elevation(road,a),road_elevation(road,b)
                if za is None or zb is None or not all(math.isfinite(z) for z in (za,zb)):
                    raise ValueError('道路高程缺失，无法进行物理能耗计算：'+rid)
                grade = (zb-za)/distance*100
                edge_id = f'{rid}:T{index}'
                mode = p['mode'] if a>=start and b<=end else 'ordinary'
                capacity = max(1,int(distance/(PARAM['vehicle_length_m']+PARAM['standing_gap_m'])))
                self.roads.append(Road(edge_id,distance,capacity,mode=='single',PARAM['headway_s']))
                if mode=='single':
                    self.blocks[edge_id] = rid+':controlled'
                weights = [(s['segment_id'], (min(b,s['fraction_end'])-max(a,s['fraction_start']))/
                            (s['fraction_end']-s['fraction_start'])) for s in segments
                           if min(b,s['fraction_end'])>max(a,s['fraction_start'])]
                for di,u,v,sign in [('ab',cuts[a],cuts[b],1),('ba',cuts[b],cuts[a],-1)]:
                    if direction not in ('both',di):
                        continue
                    seconds = {load:sum(times.get((sid,di,load),0)*weight for sid,weight in weights)
                               for load in ('empty','loaded')}
                    if any(t<=0 or not math.isfinite(t) for t in seconds.values()):
                        raise ValueError('道路缺少时间查询参数：'+rid)
                    cap = p['passing_speed_kmh'] if mode=='passing' else None
                    nominal = {load: distance/t for load,t in seconds.items()}
                    edge = dict(road=edge_id,direction=di,**{'from':u,'to':v},parent=rid,
                                length_m=distance,grade_pct=sign*grade,traffic_mode=mode,
                                start_fraction=a,end_fraction=b,passing_speed_kmh=cap,
                                uncapped_speed=nominal,
                                target_speed={load:min(s,cap/3.6) if cap else s for load,s in nominal.items()})
                    if u in self.junctions:
                        edge['conflict_group']='J:'+u
                    self.edges[edge_id,di] = edge
                    self.adj[u].append(edge)
        self.check_access()

    def check_access(self):
        # Every configured production, energy and home location must be reachable
        # in both directions before the shift can start.
        graph, reverse = defaultdict(set), defaultdict(set)
        for edge in self.edges.values():
            graph[edge['from']].add(edge['to'])
            reverse[edge['to']].add(edge['from'])
        home = next(f['node_id'] for f in self.fac.values() if f['type']=='parking')
        def reachable(arcs):
            seen, pending = {home}, [home]
            for node in pending:
                unseen = arcs[node]-seen
                seen.update(unseen)
                pending.extend(unseen)
            return seen
        connected = reachable(graph) & reachable(reverse)
        isolated = [f['id'] for f in self.fac.values() if f['node_id'] not in connected]
        if isolated:
            raise ValueError('设施不能与停车点双向到达：'+', '.join(isolated))

    def manifest(self):
        return dict(edges=list(self.edges.values()),traffic_roads=[asdict(r) for r in self.roads],
                    facilities=list(self.fac.values()),blocks=self.blocks,refuges={},arm='platoon',
                    platoon_cap=PLATOON_CAP,opposite_wait_gate_s=OPPOSITE_LIMIT,hold_max_s=HOLD_LIMIT,
                    junctions=sorted(self.junctions),source=self.source_sha,project_source=self.project_sha)


class ConfiguredRun(GuardedRun):
    def execution(self,trip,edge,t):
        record = super().execution(trip,edge,t)
        limit = edge['passing_speed_kmh']
        if limit is None:
            return record
        duration = max(record['free_duration_s'],edge['length_m']/(limit/3.6))
        speed_data = dict(edge, road=edge['road']+':without-limit', target_speed=edge['uncapped_speed'])
        q = record['payload_t']
        uncapped = self.net.motion(speed_data,q)[0]*record['execution_factor']
        _,energy,speed = self.net.motion(edge,q,duration)
        record.update(free_duration_s=duration,base_energy_kwh=energy,realized_speed_mps=speed,
                      execution_factor=duration/record['base_duration_s'],
                      passing_slowdown_s=max(0.,duration-uncapped))
        return record


def simulate(model_dir, original_dir, seed, trucks, shift, path, *, incidents=()):
    if incidents:
        from traffic_incidents import IncidentNetwork, IncidentRun
        network=IncidentNetwork(model_dir,original_dir)
        # Additional facilities can be present in the map, but the custom
        # traffic engine services only the facilities in this network.
        unsupported=[z['target'] for z in incidents if z['kind'].endswith('_out') and z['target'] not in network.fac]
        if unsupported:
            raise ValueError('故障设施不在本预设启用范围内：'+', '.join(unsupported))
        sim=IncidentRun(network,incidents,seed=seed,trucks=trucks,shift_min=shift)
    else:
        network = ConfiguredNetwork(model_dir,original_dir)
        sim = ConfiguredRun(network,network.blocks,{},'platoon',seed=seed,trucks=trucks,shift_min=shift)
    result = sim.run()
    result['kpi']['passing_slowdown_truck_min'] = sum(z.get('passing_slowdown_s',0) for z in result['road_events'])/60
    result.update(arm='platoon',manifest=network.manifest(),zone_entries=sim.engine.entries,
                  custom_road_policy=True,run_config={'narrow_m':0},guard_log=sim.guard_log,
                  guard_counts=dict(sim.guard_counts),canceled_loading=sim.canceled_loading,
                  guard_assumptions=SAFETY)
    if incidents:
        result.update(incident_plan=incidents,incident_events=sim.incident_log)
        result['kpi'].update(incident_configured=len(incidents),incident_realized=len(sim.incident_log))
    if path.exists():
        raise FileExistsError(path)
    staging = path.with_suffix('.partial')
    with gzip.open(staging,'wt',encoding='utf8',compresslevel=3) as f:
        json.dump(result,f,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    staging.replace(path)


def audit(path,data,model_dir,original_dir,*, incidents=None):
    from batch import audit as guard_audit
    evidence = guard_audit(path,data)
    network = ConfiguredNetwork(model_dir,original_dir)
    checks = Counter(evidence['guard_checks'])
    if not data['engine_complete'] or not data['audit']['passed']:
        checks['incomplete_or_internal_audit'] += 1
    if data['manifest']!=network.manifest():
        checks['published_road_policy_mismatch'] += 1
    for row in data['road_events']:
        edge = network.edges.get((row['road'],row['direction']))
        if not edge:
            checks['unpermitted_direction_or_road'] += 1
            continue
        duration = row['free_exit_s']-row['entry_s']
        limit = edge['passing_speed_kmh']
        if limit is not None and edge['length_m']/duration*3.6>limit+1e-6:
            checks['passing_speed_limit'] += 1
        if not .9-1e-8<=row['execution_factor']<=1.1+1e-8:
            checks['execution_noise_bound'] += 1
    if incidents or data.get('incident_plan'):
        from traffic_incidents import verify_incident_replay
        if incidents is not None and incidents!=data.get('incident_plan'):
            checks['incident_plan_mismatch']+=1
        checks.update(verify_incident_replay(data,network.mine,incidents or data['incident_plan']))
        evidence['checks_scope'] += ['incident windows and restricted admissions']
    evidence['guard_checks'] = dict(checks)
    evidence['passed'] = evidence['passed'] and not checks
    evidence['checks_scope'] += ['published road policy and passing speed limits']
    return evidence
