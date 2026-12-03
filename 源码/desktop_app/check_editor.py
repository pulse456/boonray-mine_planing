"""Editor invariants, directed routing, changed-resource execution and old-result safety."""
from pathlib import Path
from copy import deepcopy
import json
import subprocess
import sys
from core import Project,read,write,sha,DEFAULT_PROJECTS
from mine_editor import source_for,build_model,publish,save_draft,point_at


def main():
    folder=DEFAULT_PROJECTS/'工程验收/道路设施版本验收'
    project=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
    if project.current_revision:project.select_revision(0)
    source=source_for(project);source['_base_revision']=0
    # Start from the pristine source rather than a persisted diagnostic draft.
    from mine_editor import make_source
    mine=read(project.model_dir(0)/'mine.json');query=read(project.model_dir(0)/'query_joint_shrinkage_100.json');source=make_source(mine,'spoil');source['_base_revision']=0
    original_hashes={str(p):sha(p) for p in [project.model_dir(0)/'mine.json',project.model_dir(0)/'query_joint_shrinkage_100.json']}
    _,base_query,report=build_model(source,mine,query);assert report['passed'],report
    for key in [('dn145','empty','ab'),('dn145','loaded','ba')]:
        old=[r for r in query['rows'] if (r['truck_type'],r['payload_state'],r['direction'])==key]
        new=[r for r in base_query['rows'] if (r['truck_type'],r['payload_state'],r['direction'])==key]
        for metric in ['soc_delta_pct','travel_time_min']:
            assert abs(sum(r[metric] for r in old)-sum(r[metric] for r in new))<1e-6,metric
    invalid=deepcopy(source);invalid['facilities'][0]['access_road_id']='MISSING'
    assert not build_model(invalid,mine,query)[2]['passed']
    invalid=deepcopy(source);invalid['roads'][0]['points_m'][-1][0]+=100
    assert not build_model(invalid,mine,query)[2]['passed']
    # A disconnected active facility must not publish.
    invalid=deepcopy(source);invalid['nodes']+=[{'id':'TEST_A','xy':[10000,10000]},{'id':'TEST_B','xy':[10030,10000]}]
    invalid['roads'].append({'id':'TEST_ISLAND','from':'TEST_A','to':'TEST_B','points_m':[[10000,10000],[10030,10000]],'direction':'ab'})
    invalid['facilities'].append({'id':'TEST_PARK','label':'孤立停车场','type':'parking','xy':[10000,10000],'access_road_id':'TEST_ISLAND','access_fraction':0})
    assert any(e['code']=='FACILITY_UNREACHABLE' for e in build_model(invalid,mine,query)[2]['errors'])
    # Add a two-way road between existing nodes and explicitly use an old donor.
    r=source['roads'][0];a=deepcopy(next(n for n in source['nodes'] if n['id']==r['from']))
    source['nodes'].append({'id':'EDIT_NODE','xy':[a['xy'][0]+80,a['xy'][1]+40]})
    source['roads'].append({'id':'EDIT_ROAD','from':r['from'],'to':'EDIT_NODE','points_m':[a['xy'],[a['xy'][0]+35,a['xy'][1]+35],[a['xy'][0]+80,a['xy'][1]+40]],
        'direction':'both','parameter_donor_road_id':r['id'],'donor_start_fraction':0.,'donor_end_fraction':1.,'z_start_m':None,'z_end_m':None})
    # Add an eleventh shovel and sixth station. Move a facility, remove an unused dump.
    for kind,new_id in [('overburden_shovel','EDIT_SHOVEL'),('swap_station','EDIT_STATION')]:
        old=deepcopy(next(f for f in source['facilities'] if f['type']==kind))
        old.update(id=new_id,label='编辑新增'+new_id,access_road_id='EDIT_ROAD',access_fraction=.5,xy=point_at(source['roads'][-1]['points_m'],.5))
        source['facilities'].append(old)
    source['facilities'][0]['xy']=point_at(next(r for r in source['roads'] if r['id']==source['facilities'][0]['access_road_id'])['points_m'],source['facilities'][0]['access_fraction'])
    drop=next(f['id'] for f in source['facilities'] if f['type']=='spoil_dump');source['facilities']=[f for f in source['facilities'] if f['id']!=drop]
    save_draft(project,source);revision,report=publish(project,source,'道路新增、设施移动增减及动态资源工程验收')
    assert all(sha(Path(p))==v for p,v in original_hashes.items())
    assert report['passed'] and project.current_revision==revision
    project.meta['scenario'].update(truck_count=12,shovel_count=11,station_count=6,shift_min=180.,seed=20880073);project.save()
    def job(kind,payload):
        j=project.new_job(kind,payload);p=project.root/'jobs'/f'{j["id"]}.json'
        subprocess.run([sys.executable,str(Path(__file__).parent/'main.py'),'--worker',str(p)],check=True)
        row=read(p);assert row['state']=='succeeded',row;return read(project.root/row['output'])
    route=job('route',{'from_id':'EDIT_SHOVEL','to_id':'EDIT_STATION','payload_state':'empty'})
    assert route['mine_revision']==revision
    result=job('run',{'scenario':project.meta['scenario']})
    assert result['audit']['passed'] and result['parameters']['shovel_count']==11 and result['parameters']['station_count']==6,result['audit']
    before=sha(project.root/f'runs/{result["run_id"]}/result.json')
    project.select_revision(0)
    recheck=job('audit',{'result_file':f'runs/{result["run_id"]}/result.json'})
    assert recheck['matches_saved'] and recheck['audit']['passed']
    assert before==sha(project.root/f'runs/{result["run_id"]}/result.json')
    project.select_revision(revision)
    write(Path(__file__).parent/'verification/editor_v2.json',{'passed':True,'project':str(project.file),'revision':revision,
      'parameter_time_soc_conservation':True,'invalid_access_blocked':True,'invalid_connection_blocked':True,'island_blocked':True,
      'dynamic_shovels':11,'dynamic_stations':6,'new_run_tons':result['kpi']['total_tons'],'audit_passed':True,
      'old_model_unchanged':True,'audit_pins_old_run_revision_after_switch':True,'new_baseline_runs':0})
    print('Editor engineering workflow passed')


if __name__=='__main__':main()
