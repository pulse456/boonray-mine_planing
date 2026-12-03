"""End-to-end local HTTP checks, including packaged executable computation."""
from pathlib import Path
import urllib.request,urllib.error,json,time,csv,io,sys

W=Path(__file__).resolve().parent
BASE='http://127.0.0.1:'+str(sys.argv[1] if len(sys.argv)>1 else 8766)

def request(path,body=None,raw=False):
    data=None if body is None else body.encode() if isinstance(body,str) else json.dumps(body).encode()
    req=urllib.request.Request(BASE+path,data=data,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=60) as r:
        b=r.read();return b if raw else json.loads(b)

def main():
    checks={};overview=request('/api/overview');assert overview['data']['counts']['tasks']==13998;checks['overview']=True
    assert overview.get('solver_backend')=='ortools_min_cost_flow','Packaged solver must match research backend'
    checks['ortools_backend_available']=True
    slices=request('/api/slices?limit=2');assert slices['total']==5710 and len(slices['rows'])==2;checks['slice_query']=True
    est=request('/api/estimate',{'distance_km':3,'grade_pct':5,'payload_state':'loaded'});assert 0<est['soc_delta_pct']<100;checks['quick_estimate']=True
    route=request('/api/estimate',{'from_id':'EX01','to_id':'COAL_DUMP','truck_type':'dn145','payload_state':'loaded'});assert route['segment_count']>0;checks['real_route']=True
    try:request('/api/estimate',{'distance_km':-1});raise AssertionError('negative distance accepted')
    except urllib.error.HTTPError as e:assert e.code==400
    checks['invalid_distance_rejected']=True
    job=request('/api/run',{'policies':['fixed_0p050'],'replicates':1,'scenario':{'truck_count':20,'shift_min':120},'cost_parameters':{}})
    deadline=time.time()+90
    while True:
        state=request('/api/jobs/'+job['job_id'])
        if state['state']!='running':break
        if time.time()>deadline:raise TimeoutError('Packaged computation timeout')
        time.sleep(1)
    assert state['state']=='complete',state
    result=state['result']['results'][0];assert result['audit']['passed'],result['audit']
    assert result['cost']['total_accounted_cost'] is None;checks['frozen_model_simulation']=True;checks['missing_cost_not_zero']=True
    export=request('/api/export/'+job['job_id']+'?format=csv',raw=True).decode('utf-8-sig');rows=list(csv.reader(io.StringIO(export)))
    assert float(rows[1][2])==result['kpi']['total_tons'];checks['csv_matches_computation']=True
    html=request('/api/export/'+job['job_id']+'?format=html',raw=True).decode();assert '电耗为配置容量换算值' in html;checks['report_export']=True
    record={'base':BASE,'checks':checks,'test_job_id':job['job_id'],'actual_kpi':result['kpi'],'actual_audit':result['audit']}
    (W/'results'/('api_checks_'+BASE.rsplit(':',1)[1]+'.json')).write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'checks':checks,'audit_passed':result['audit']['passed'],'tons':result['kpi']['total_tons']},ensure_ascii=False))

if __name__=='__main__':main()
