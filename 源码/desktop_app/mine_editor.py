"""Versioned editable source, explicit topology and length-conserving parameter transfer."""
from pathlib import Path
from collections import defaultdict,deque
from copy import deepcopy
from shutil import copyfile
import math
import statistics
import uuid
from core import read,write,sha,stamp,data_root
from terrain_model import road_elevation
from road_traffic import policy as traffic_policy

KINDS={'coal_shovel','overburden_shovel','coal_unload','spoil_dump','swap_station','parking'}
DIRECTIONS={'both','ab','ba','closed'}


def length(points):return sum(math.dist(a,b) for a,b in zip(points,points[1:]))


def point_at(points,ratio):
    total=length(points);target=max(0,min(1,ratio))*total
    for a,b in zip(points,points[1:]):
        d=math.dist(a,b)
        if target<=d and d>0:return [a[i]+(b[i]-a[i])*target/d for i in range(2)]
        target-=d
    return list(points[-1])


def cut(points,start,end):
    total=length(points);out=[point_at(points,start)];distance=0
    for a,b in zip(points,points[1:]):
        distance+=math.dist(a,b)
        if start*total+1e-7<distance<end*total-1e-7:out.append(list(b))
    out.append(point_at(points,end));return out


def lonlat(xy,metadata):
    origin=metadata['origin_lonlat'];radius=metadata['earth_radius_m']
    return [origin[0]+math.degrees(xy[0]/(radius*math.cos(math.radians(origin[1])))),origin[1]+math.degrees(xy[1]/radius)]


def profiles(case,mine):
    """Preserve existing resource service settings, not the source JSON's generic 5 min."""
    result={}
    if case=='spoil':
        raw=read(data_root(case)/'model/shovel_profiles.json')
        for key,p in raw.items():result[key]={'loading_min':p['loading_min'],'empty_factor':p['energy_factor'],'loaded_factor':p['haul_factor']}
    else:
        plans=read(data_root(case)/'model/shovel_plans.json').get('profiles',{})
        ids=[f['id'] for f in mine['facilities'] if f['type'] in {'coal_shovel','overburden_shovel'}]
        for i,key in enumerate(ids):
            if key in plans:
                p=plans[key];result[key]={'loading_min':p['loading_min'],'empty_factor':p['empty_factor'],'loaded_factor':p['loaded_factor']}
                continue
            f=next(f for f in mine['facilities'] if f['id']==key)
            if i>=10:raise ValueError('缺少扩容电铲的服务档案：'+key)
            factor=[.82,.88,.95,1,1.05,1.1,1.16,1.22,1.3,1.38][i]
            result[key]={'loading_min':4.2+i%4*.35+(.25 if f['type']=='overburden_shovel' else 0),
                         'empty_factor':factor,'loaded_factor':.92+factor*.12}
    return result


def make_source(mine,case):
    source={'schema':'editable-mine-source.v1','metadata':deepcopy(mine['metadata']),
            'nodes':deepcopy(mine['nodes']),'roads':deepcopy(mine['roads']),'facilities':deepcopy(mine['facilities'])}
    ps=profiles(case,mine)
    for road in source['roads']:
        road.setdefault('direction','closed' if road.get('blocked') else 'both')
        road['parameter_donor_road_id']=road['id'];road['donor_start_fraction']=0.;road['donor_end_fraction']=1.
    for f in source['facilities']:
        f['access_road_id']=f['road_id'];f['access_fraction']=f['road_fraction']
        f['label']=f.get('label',f.get('name',f['id']))
        if f['id'] in ps:f['operating_profile']=ps[f['id']]
    return source


def source_for(project):
    draft=project.root/'drafts/mine_source.json'
    if draft.exists():return read(draft)
    source=project.model_dir()/'source.json'
    result=read(source) if source.exists() else make_source(read(project.model_dir()/'mine.json'),project.meta['case'])
    result['_base_revision']=project.current_revision
    return result


def save_draft(project,source):
    write(project.root/'drafts/mine_source.json',source)


def topology(source):
    """Validate explicit source identity before producing any new model files."""
    issues=[];warnings=[];nodes={};roads={};facilities={}
    def error(code,identity,message):issues.append({'code':code,'id':str(identity),'message':message})
    for kind,rows,dest in [('节点',source['nodes'],nodes),('道路',source['roads'],roads),('设施',source['facilities'],facilities)]:
        for row in rows:
            key=str(row.get('id','')).strip()
            if not key or key in dest:error('DUPLICATE_ID',key,kind+'身份为空或重复')
            dest[key]=row
    for key,node in nodes.items():
        try:
            if len(node['xy'])!=2 or not all(math.isfinite(float(x)) for x in node['xy']):raise ValueError()
        except (KeyError,TypeError,ValueError):error('NODE_COORDINATE',key,'节点坐标必须为有限米制坐标')
    geometry_seen={}
    for key,road in roads.items():
        if road.get('direction') not in DIRECTIONS:error('DIRECTION',key,'方向应为both、ab、ba或closed')
        try:traffic_policy(road)
        except ValueError as issue:error('TRAFFIC_POLICY',key,str(issue))
        if road.get('from') not in nodes or road.get('to') not in nodes:
            error('NODE_MISSING',key,'起终节点不存在');continue
        try:
            points=road['points_m']
            if len(points)<2 or any(len(p)!=2 or not all(math.isfinite(float(x)) for x in p) for p in points) or length(points)<.1:raise ValueError()
            if road['from']==road['to']:error('SELF_LOOP',key,'道路起终节点相同')
            if any(road.get(k) is not None and not math.isfinite(float(road[k])) for k in ['z_start_m','z_end_m']):
                error('ELEVATION',key,'高程应为有限数或留空')
            if math.dist(points[0],nodes[road['from']]['xy'])>.1 or math.dist(points[-1],nodes[road['to']]['xy'])>.1:
                error('ENDPOINT_MISMATCH',key,'道路端点几何与连接节点不一致')
            signature=tuple(tuple(round(v,3) for v in p) for p in points)
            signature=min(signature,tuple(reversed(signature)))
            if signature in geometry_seen:error('DUPLICATE_ROAD',key,'与道路'+geometry_seen[signature]+'几何重复')
            else:geometry_seen[signature]=key
        except (TypeError,KeyError,ValueError):error('ROAD_GEOMETRY',key,'道路几何无效或长度不足0.1 m')
    counts=defaultdict(int)
    for key,f in facilities.items():
        if f.get('type') not in KINDS:error('FACILITY_TYPE',key,'设施类型不受支持')
        counts[f.get('type')]+=1
        rid=f.get('access_road_id')
        if rid not in roads:error('FACILITY_ACCESS',key,'接入道路不存在');continue
        if roads[rid].get('direction')=='closed':error('FACILITY_CLOSED',key,'设施接入道路已关闭')
        try:
            fraction=float(f['access_fraction'])
            if not math.isfinite(fraction) or not 0<=fraction<=1:raise ValueError()
            xy=f['xy']
            if len(xy)!=2 or not all(math.isfinite(float(v)) for v in xy):raise ValueError()
            distance=math.dist(xy,point_at(roads[rid]['points_m'],fraction))
            if distance>100:error('ACCESS_DISTANCE',key,f'设施距指定接入点{distance:.1f} m，超过100 m')
            if f['type'] in {'coal_shovel','overburden_shovel'}:
                p=f['operating_profile']
                if any(not math.isfinite(float(p[k])) or float(p[k])<=0 for k in ['loading_min','empty_factor','loaded_factor']):raise ValueError()
        except (KeyError,TypeError,ValueError):error('FACILITY_PARAMETERS',key,'设施坐标、接入比例或作业参数无效')
    for kind in ['parking','swap_station']:
        if not counts[kind]:error('RESOURCE_MISSING',kind,'至少需要一处'+kind)
    if not counts['coal_shovel']+counts['overburden_shovel']:error('RESOURCE_MISSING','shovel','至少需要一台电铲')
    if counts['coal_shovel'] and not counts['coal_unload']:error('MATERIAL_FLOW','coal','采煤电铲缺少原煤受料点')
    if counts['overburden_shovel'] and not counts['spoil_dump']:error('MATERIAL_FLOW','spoil','剥离电铲缺少排土点')
    return {'passed':not issues,'errors':issues,'warnings':warnings,'counts':dict(counts)}


def build_model(source,donor_mine,donor_query):
    report=topology(source)
    if not report['passed']:return None,None,report
    metadata=deepcopy(source['metadata']);metadata.update(version='desktop-editable-mine.v2',traffic_direction='explicit_per_road')
    nodes={n['id']:deepcopy(n) for n in source['nodes']};roads=deepcopy(source['roads']);facilities=deepcopy(source['facilities']);segments=[]
    for r in roads:
        L=length(r['points_m']);fractions=[0.,1.]+[i*30/L for i in range(1,math.ceil(L/30))]
        fractions+=[float(f['access_fraction']) for f in facilities if f['access_road_id']==r['id']]
        fractions=sorted(set(round(x,12) for x in fractions));r['length_m']=L;r['blocked']=r['direction']=='closed'
        r['geometry_lonlat']=[lonlat(p,metadata) for p in r['points_m']]
        r['node_at_fraction']={}
        for frac in fractions:
            node=r['from'] if frac==0 else r['to'] if frac==1 else f'{r["id"]}:P{frac:.12f}'
            xy=point_at(r['points_m'],frac);r['node_at_fraction'][str(frac)]=node
            height=road_elevation(r,frac)
            nodes[node]={'id':node,'xy':xy,'lonlat':lonlat(xy,metadata),'z_m':height,'elevation_source':r.get('elevation_source','configured_elevation')}
        for i,(a,b) in enumerate(zip(fractions,fractions[1:])):
            if b-a<1e-10:continue
            pts=cut(r['points_m'],a,b);distance=length(pts)
            za=road_elevation(r,a);zb=road_elevation(r,b);grade=(zb-za)/distance*100 if za is not None and zb is not None else None
            segments.append({'segment_id':f'{r["id"]}:E{i:05d}','road_id':r['id'],'from_node':r['node_at_fraction'][str(a)],
                'to_node':r['node_at_fraction'][str(b)],'distance_m':distance,'points_m':pts,'geometry_lonlat':[lonlat(p,metadata) for p in pts],
                'grade_ab_pct':grade,'grade_ba_pct':-grade if grade is not None else None,'z_start_m':za,'z_end_m':zb,'fraction_start':a,'fraction_end':b,'direction':r['direction']})
        if abs(sum(s['distance_m'] for s in segments if s['road_id']==r['id'])-L)>1e-5:
            raise AssertionError('切片弧长不守恒')
    roads_by_id={r['id']:r for r in roads}
    for f in facilities:
        r=roads_by_id[f['access_road_id']];fraction=round(float(f['access_fraction']),12)
        f.update(road_id=r['id'],road_fraction=fraction,node_id=r['node_at_fraction'][str(fraction)],lonlat=lonlat(f['xy'],metadata),name=f['label'])
        height=road_elevation(r,fraction)
        if height is not None:f.update(z_m=height,elevation_source=r.get('elevation_source','configured_elevation'))
        f['access_xy']=point_at(r['points_m'],fraction);f['access_distance_m']=math.dist(f['xy'],f['access_xy'])
        if f['access_distance_m']>1:report['warnings'].append({'code':'DISPLAY_ACCESS_OFFSET','id':f['id'],
            'message':f'显示位置距道路接入点{f["access_distance_m"]:.1f} m。路线终点为接入点，若需计入支路请新增道路。'})
    mine={'metadata':metadata,'nodes':list(nodes.values()),'roads':roads,'facilities':facilities,'segments':segments}
    # Connectivity is checked on directed slice arcs after insertion of facility accesses.
    adj=defaultdict(set);reverse=defaultdict(set);weak=defaultdict(set)
    for s in segments:
        u,v=s['from_node'],s['to_node'];direction=s['direction']
        arcs=[] if direction=='closed' else [(u,v),(v,u)] if direction=='both' else [(u,v)] if direction=='ab' else [(v,u)]
        for a,b in arcs:adj[a].add(b);reverse[b].add(a);weak[a].add(b);weak[b].add(a)
    def reachable(start,graph):
        visited={start};queue=[start]
        for item in queue:
            for target in graph[item]:
                if target not in visited:visited.add(target);queue.append(target)
        return visited
    anchor=facilities[0]['node_id'];forward=reachable(anchor,adj);backward=reachable(anchor,reverse)
    for f in facilities:
        if f['node_id'] not in forward or f['node_id'] not in backward:
            report['errors'].append({'code':'FACILITY_UNREACHABLE','id':f['id'],'message':'设施不在共同可双向到达的生产网络中，请检查单行规则、连接及返场路径'})
    unused=set(weak);components=[]
    while unused:
        group=reachable(next(iter(unused)),weak);unused-=group;components.append(len(group))
    if len(components)>1:report['warnings'].append({'code':'ISOLATED_ROADS','message':f'发现{len(components)}个道路连通分量，设施区之外的孤立道路未自动连接'})
    report.update(passed=not report['errors'],weak_component_sizes=sorted(components,reverse=True),road_count=len(roads),slice_count=len(segments),facility_count=len(facilities))
    if not report['passed']:return mine,None,report
    # Parameter migration integrates donor intensity over matching fractional road coverage.
    donor_segments=defaultdict(list);lookup={}
    for s in donor_mine['segments']:donor_segments[s['road_id']].append(s)
    for q in donor_query['rows']:lookup[(q['segment_id'],q['direction'],q['truck_type'],q['payload_state'])]=q
    pools=defaultdict(list)
    def category(g):return 'unknown' if g is None else 'down' if g<-2 else 'up' if g>2 else 'flat'
    for q in donor_query['rows']:
        pools[(q['truck_type'],q['payload_state'],category(q.get('grade_pct')))].append(q)
    rows=[];mapping=[];source_distance=defaultdict(float)
    for s in segments:
        r=roads_by_id[s['road_id']];donor=r.get('parameter_donor_road_id');start=r.get('donor_start_fraction',0);end=r.get('donor_end_fraction',1)
        a=start+(end-start)*s['fraction_start'];b=start+(end-start)*s['fraction_end'];lo,hi=sorted([a,b]);weights=[]
        for old in donor_segments.get(donor,[]):
            overlap=max(0,min(hi,old['fraction_end'])-max(lo,old['fraction_start']))
            if overlap>1e-12:weights.append((old,overlap))
        supported=sum(w for _,w in weights)>=hi-lo-1e-8 and hi-lo>1e-12
        if donor and not supported:raise ValueError('指定参数来源道路覆盖不足：'+r['id'])
        reason=None
        if supported and s['grade_ab_pct'] is not None:
            grades=[o.get('grade_ab_pct') for o,w in weights if o.get('grade_ab_pct') is not None]
            old_grade=statistics.median(grades)*(1 if end>=start else -1) if grades else None
            if old_grade is not None and abs(old_grade-s['grade_ab_pct'])>3:
                supported=False;reason='新旧坡度差超过3个百分点，转为工况回退'
        kind='length_weighted_transfer' if supported else 'similar_condition_fallback'
        source_distance[kind]+=s['distance_m']
        mapping.append({'segment_id':s['segment_id'],'source':kind,'donor_road_id':donor if supported else None,
                        'donor_segment_ids':[o['segment_id'] for o,w in weights] if supported else [], 'donor_fraction':[a,b], 'distance_m':s['distance_m'],'fallback_reason':reason})
        for direction in ['ab','ba']:
            grade=s['grade_ab_pct'] if direction=='ab' else s['grade_ba_pct']
            for truck in ['dn145','dn105']:
                for payload in ['empty','loaded']:
                    if supported:
                        old_direction=direction if end>=start else ('ba' if direction=='ab' else 'ab')
                        entries=[(lookup[(old['segment_id'],old_direction,truck,payload)],w) for old,w in weights];total=sum(w for q,w in entries)
                        rate=sum(q['soc_delta_pct']/q['distance_m']*w for q,w in entries)/total
                        tau=sum(q['travel_time_min']/q['distance_m']*w for q,w in entries)/total
                    else:
                        candidates=pools.get((truck,payload,category(grade))) or [q for key,qs in pools.items() if key[:2]==(truck,payload) for q in qs]
                        if not candidates:raise ValueError('缺少车型与载荷的回退参数')
                        rate=statistics.median(q['soc_delta_pct']/q['distance_m'] for q in candidates)
                        tau=statistics.median(q['travel_time_min']/q['distance_m'] for q in candidates)
                    distance=s['distance_m'];rows.append({'segment_id':s['segment_id'],'road_id':r['id'],'direction':direction,'truck_type':truck,'payload_state':payload,
                        'distance_m':distance,'travel_time_min':tau*distance,'soc_delta_pct':rate*distance,'speed_kmh':.06/tau,
                        'soc_drop_pct_per_km':rate*1000,'grade_pct':grade,'source':kind,'capacity_kwh_assumed':800.,
                        'energy_kwh_per_km':rate*8000.,'grade_source':'configured_elevation' if grade is not None else 'unknown',
                        'confidence':'transferred_or_scenario_estimate_not_new_measurement'})
    report['parameter_source_length_m']=dict(source_distance)
    query={'metadata':{**metadata,'no_refitting':True,'migration':'unit_intensity_length_integration'},'rows':rows,'mapping':mapping}
    return mine,query,report


def draft_model(project,source):
    """A traffic-only revision keeps geometry, segment IDs and query bytes."""
    folder=project.model_dir()
    old_mine=read(folder/'mine.json')
    previous=read(folder/'source.json') if (folder/'source.json').exists() else make_source(old_mine,project.meta['case'])
    def geometry(s):
        return ([{k:v for k,v in r.items() if k!='traffic'} for r in s['roads']],s['nodes'],s['facilities'],s['metadata'])
    if geometry(source)!=geometry(previous):
        mine,query,report=build_model(source,read(project.model_dir(0)/'mine.json'),
                                      read(project.model_dir(0)/'query_joint_shrinkage_100.json'))
        return mine,query,report,False
    report=topology(source)
    if not report['passed']:return None,None,report,False
    configured={r['id']:traffic_policy(r) for r in source['roads'] if 'traffic' in r}
    for road in old_mine['roads']:
        if road['id'] in configured:road['traffic']=configured[road['id']]
        else:road.pop('traffic',None)
    report.update(road_count=len(old_mine['roads']),slice_count=len(old_mine['segments']),traffic_only=True)
    return old_mine,None,report,True


def publish(project,source,note):
    if not note.strip():raise ValueError('请填写本次修改说明')
    if source.get('_base_revision',project.current_revision)!=project.current_revision:raise ValueError('草稿基于其他版本，请切回对应版本或从当前版本新建草稿')
    mine,query,report,traffic_only=draft_model(project,source)
    write(project.root/'drafts/check_report.json',report)
    if not report['passed']:raise ValueError('模型未通过检查：'+report['errors'][0]['message'])
    revisions=deepcopy(project.meta.get('mine_revisions',{}))
    if '0' not in revisions:
        revisions['0']={'directory':'models','files':deepcopy(project.meta['model_files']),'note':'原始冻结模型','created':project.meta['created']}
    existing=[int(f.name[1:]) for f in (project.root/'models/revisions').glob('r[0-9][0-9][0-9][0-9]') if f.is_dir()]
    revision=max([*map(int,revisions),*existing])+1;rel=f'models/revisions/r{revision:04d}';folder=project.root/rel
    if folder.exists():raise ValueError('版本目录已存在，请重新载入项目状态')
    staging=folder.parent/('.building_'+uuid.uuid4().hex);staging.mkdir(parents=True)
    for name,value in [('mine.json',mine),('source.json',source),('check_report.json',report)]:write(staging/name,value)
    if traffic_only:copyfile(project.model_dir()/'query_joint_shrinkage_100.json',staging/'query_joint_shrinkage_100.json')
    else:write(staging/'query_joint_shrinkage_100.json',query)
    if project.root.resolve() not in folder.resolve().parents or project.root.resolve() not in staging.resolve().parents:raise ValueError('版本目录越出项目范围')
    staging.rename(folder)
    hashes={(folder/name).relative_to(project.root).as_posix():sha(folder/name) for name in ['mine.json','query_joint_shrinkage_100.json','source.json','check_report.json']}
    revisions[str(revision)]={'directory':rel,'files':hashes,'created':stamp(),'note':note,'parent_revision':project.current_revision}
    project.meta.update(mine_revisions=revisions,current_revision=revision);project.save()
    # Keep the user's draft as a saved record. Start a fresh draft explicitly from current revision.
    draft=deepcopy(source);draft['_base_revision']=revision
    write(project.root/'drafts/mine_source.json',draft)
    return revision,report
