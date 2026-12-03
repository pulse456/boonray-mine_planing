"""Local application contracts; engineering tests, not additional thesis experiments."""
from pathlib import Path
import argparse,csv,io,json,time,urllib.request,urllib.error
W=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8767);p.add_argument('--app-root',type=Path,default=W);a=p.parse_args();base=f'http://127.0.0.1:{a.port}';checks=[]
    def request(path,data=None):
        r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode('utf-8'),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(r,timeout=120) as f:return json.load(f)
    def invalid(path,data):
        try:request(path,data)
        except urllib.error.HTTPError as e:return e.code==400
        return False
    def check(name,value):checks.append({'name':name,'passed':bool(value)});assert value,name
    expected=len(json.loads((W/'model/mine.json').read_text(encoding='utf-8'))['segments'])
    o=request('/api/overview');check('overview_migration_not_historical_slice_count',o['data']['slices']['30']==expected and o['historical_validation_only'])
    m=request('/api/mine');check('29_facility_model',len(m['facilities'])==29)
    q=request('/api/slices?limit=1');sid=q['rows'][0]['segment_id'];check('query_provenance',q['total']==expected and 'source' in q['rows'][0])
    mapping=request('/api/mapping?segment_id='+urllib.parse.quote(sid));check('mapping_query',bool(mapping['parts']))
    e=request('/api/estimate',{'from_id':'FAC_001','to_id':'FAC_020','truck_type':'dn145','payload_state':'loaded'});check('pit_coal_unload_route',e['distance_km']>0 and e['soc_delta_pct']>0)
    check('unknown_endpoint_blocked',invalid('/api/estimate',{'from_id':'WRONG','to_id':'FAC_020'}))
    check('partial_endpoint_blocked',invalid('/api/estimate',{'from_id':'FAC_001'}))
    check('negative_distance_blocked',invalid('/api/estimate',{'distance_km':-1}))
    # Deliberately impossible coal target confirms that total tonnage alone is insufficient.
    payload={'policies':['fixed_0p050'],'replicates':1,'target_tons':1,'target_coal_tons':1e9,'scenario':{'truck_count':8,'shift_min':180},'cost_parameters':{}}
    j=request('/api/run',payload);jobid=j['job_id'];start=time.time()
    while True:
        d=request('/api/jobs/'+jobid)
        if d['state']!='running':break
        assert time.time()-start<180,'Application job timeout';time.sleep(.3)
    check('asynchronous_job_completes',d['state']=='complete');r=d['result']['results'][0]
    check('material_target_gates_recommendation',r['target_met'] and not r['material_target_met']['coal'] and not r['eligible_for_recommendation'])
    check('missing_fees_not_free',r['cost']['total_accounted_cost'] is None)
    check('replay_archive_exists',(a.app_root/r['replay_file']).exists())
    for fmt in ['csv','json','html']:
        with urllib.request.urlopen(base+f'/api/export/{jobid}?format={fmt}') as f:raw=f.read()
        if fmt=='csv':
            rr=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))));check('csv_material_columns','coal_unloaded_tons' in rr[0] and 'overburden_tons' in rr[0])
        elif fmt=='json':check('json_same_result',json.loads(raw)['results'][0]['kpi']['total_tons']==r['kpi']['total_tons'])
        else:check('html_material_columns','原煤卸载量'.encode() in raw and '剥离量'.encode() in raw)
    result={'base_url':base,'tests':checks,'passed':all(c['passed'] for c in checks),'route_example':e,'engineering_job_id':jobid,'engineering_result':r,'purpose':'application_verification_not_new_research_experiments'}
    (W/f'results/api_test_report_{a.port}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':result['passed'],'checks':len(checks),'route_example':e},ensure_ascii=False))
if __name__=='__main__':main()
