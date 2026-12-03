"""Inject published model data into an isolated frozen policy process."""
from collections import defaultdict
from pathlib import Path
import hashlib
import json
from core import read,sha


def install(project,revision):
    import frozen_engine as frozen
    from src import simulator as legacy
    from src.real_route_network import RealRouteNetwork as OriginalNetwork
    folder=project.model_dir(revision);mine=read(folder/'mine.json');query=read(folder/'query_joint_shrinkage_100.json')
    # The baseline revision keeps the original initialization path exactly.
    class PublishedNetwork(OriginalNetwork):
        def __init__(self,*args,**kwargs):
            self.mine=mine;self.segments=mine['segments'];self.facilities={f['id']:f for f in mine['facilities']}
            self.resource_nodes={k:f['node_id'] for k,f in self.facilities.items()};self.nodes={}
            for s in self.segments:
                self.nodes[s['from_node']]=tuple(s['geometry_lonlat'][0]);self.nodes[s['to_node']]=tuple(s['geometry_lonlat'][-1])
            self.bounds={'min_x':min(p[0] for p in self.nodes.values()),'max_x':max(p[0] for p in self.nodes.values()),
                         'min_y':min(p[1] for p in self.nodes.values()),'max_y':max(p[1] for p in self.nodes.values())}
            self.route_cache={};self.trees={};self.adj=defaultdict(list);self.connector_radius_m=0;self.resource_topology_connector_count=0
            self.table_path=folder/'query_joint_shrinkage_100.json';self.metadata=query['metadata']
            rows={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in query['rows']}
            from operations import road_directions
            directions=road_directions(mine)
            for s in self.segments:
                for direction,u,v,points in [('ab',s['from_node'],s['to_node'],s['geometry_lonlat']),('ba',s['to_node'],s['from_node'],list(reversed(s['geometry_lonlat'])))]:
                    allowed=s.get('direction') or directions.get(s.get('road_id'),'both')
                    if allowed=='closed' or allowed not in {'both',direction}:continue
                    for typ in ['dn145','dn105']:
                        for payload in ['empty','loaded']:
                            r=rows[(s['segment_id'],direction,typ,payload)]
                            self.adj[(typ,payload,u)].append((v,r['travel_time_min'],r['soc_delta_pct'],s['distance_m'],s['segment_id'],points,r['source']))
    frozen.RealRouteNetwork=PublishedNetwork
    from mine_editor import profiles
    # Frozen legacy IDs get their original service profiles. Newly edited
    # facilities carry explicit profiles; never ask the legacy indexer to
    # invent a profile for them, or overwrite their declared settings.
    legacy_profiles=profiles(project.meta['case'],read(project.model_dir(0)/'mine.json'))
    items=[]
    for f in mine['facilities']:
        material='coal' if f['type'] in {'coal_shovel','coal_unload'} else 'spoil' if f['type'] in {'overburden_shovel','spoil_dump'} else None
        item={**f,'material':material,'x':f['lonlat'][0],'y':f['lonlat'][1]}
        if 'shovel' in f['type'] and 'operating_profile' not in item:
            if f['id'] not in legacy_profiles:raise ValueError('电铲缺少可追溯的服务参数：'+f['id'])
            item['operating_profile']=legacy_profiles[f['id']]
        items.append(item)
    parks=[f for f in items if f['type']=='parking'];shovels=[f for f in items if f['type'] in {'coal_shovel','overburden_shovel'}]
    stations=[f for f in items if f['type']=='swap_station']
    legacy.RESOURCE_LAYOUT={'parking':parks[0],'parkings':parks,'shovels':shovels,'stations':stations,'dumps':[f for f in items if f['type'] in {'coal_unload','spoil_dump'}]}
    legacy.RESOURCE_BY_ID={f['id']:f for f in items}
    # Build service resources from published profiles, not original facility IDs.
    def make_shovels(self):
        selected=shovels[:int(self.scenario['shovel_count'])]
        if len(selected)!=int(self.scenario['shovel_count']):raise ValueError('所选电铲数超过矿场可用数量')
        return [legacy.Shovel(f['id'],f['material'],f['operating_profile']['loading_min']*float(self.scenario['loading_time_factor']),
                    f['operating_profile']['empty_factor'],f['operating_profile']['loaded_factor']) for f in selected]
    legacy.SmallScaleSimulator.make_shovels=make_shovels
    original_sim=frozen.OperationsSimulator
    class PublishedSimulator(original_sim):
        def __init__(self,*args,**kwargs):
            scenario=dict(kwargs.get('scenario',{}));scenario.update(active_counts);kwargs['scenario']=scenario
            super().__init__(*args,**kwargs)
            self.scenario['published_active_shovel_ids']=[s.shovel_id for s in self.shovels]
            self.scenario['published_active_station_ids']=[s.station_id for s in self.stations]
    active_counts={}
    frozen.OperationsSimulator=PublishedSimulator;frozen.FACADE.SmallScaleSimulator=PublishedSimulator
    def counts(values):
        if values['shovel_count']>len(shovels) or values['station_count']>len(stations):raise ValueError('运营数量超过当前矿场的设施数量，请修改场景或增加设施')
        from operations import selected_facilities
        selected_s,selected_q=selected_facilities(mine,values)
        by_id={f['id']:f for f in items}
        shovels[:]=[by_id[f['id']] for f in selected_s]
        stations[:]=[by_id[f['id']] for f in selected_q]
        active_counts.update(shovel_count=int(values['shovel_count']),station_count=int(values['station_count']))
    return counts


def run_published(engine,scenario,**kwargs):
    """Clamp legacy argument validation only; injected scenario retains actual counts."""
    result=engine.run('ss_d3qn_b',seed=int(scenario['seed']),truck_count=int(scenario['truck_count']),
        shovel_count=min(10,int(scenario['shovel_count'])),station_count=min(5,int(scenario['station_count'])),
        battery_packs_per_station=int(scenario['battery_packs_per_station']),shift_min=scenario['shift_min'],**kwargs)
    for key in ['shovel_count','station_count']:result['parameters'][key]=int(scenario[key]);result['kpi'][key]=int(scenario[key])
    log=result['replay_log'];log['scenario'].update(shovel_count=int(scenario['shovel_count']),station_count=int(scenario['station_count']))
    denominator=scenario['shift_min']*scenario['station_count']*scenario['battery_packs_per_station']
    result['kpi']['charging_slot_utilization_pct']=100*sum(max(0,min(scenario['shift_min'],e['ready_at'])-e['charge_start']) for e in log['charging_events'])/denominator
    return result
