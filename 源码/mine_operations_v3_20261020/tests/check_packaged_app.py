"""Launch only the newly built exe, compare its model and production to source."""
from pathlib import Path
import sys,subprocess,json,time,urllib.request,urllib.error,socket
W=Path(__file__).resolve().parents[1];sys.path.insert(0,str(W))
from operations_engine import OperatingEngine

def main():
    exe=W/'delivery/线性充电与矿区运营决策支持V3/线性充电与矿区运营决策支持V3.exe'
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
    process=subprocess.Popen([str(exe),'--port',str(port),'--no-browser'],cwd=exe.parent,creationflags=subprocess.CREATE_NO_WINDOW)
    base=f'http://127.0.0.1:{port}'
    def call(path,payload=None):
        req=urllib.request.Request(base+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=90) as r:return json.loads(r.read())
        except urllib.error.HTTPError as exc:raise RuntimeError(exc.read().decode()) from exc
    try:
        until=time.monotonic()+60
        while True:
            try:overview=call('/api/overview');break
            except (OSError,ValueError):
                if time.monotonic()>until or process.poll() is not None:raise
                time.sleep(.2)
        assert overview['solver_backend']=='ortools_min_cost_flow',overview['solver_backend']
        e=OperatingEngine();actual=call('/api/map')['model_sha256'];assert actual==e.table_hash,(actual,e.table_hash)
        policies=['basic','fixed_0p050','ss_ambc','d3qn_mcf'];payload={'policies':policies,'replicates':1,'scenario':{'truck_count':20,'shift_min':360},'cost_parameters':{}}
        job=call('/api/run',payload)['job_id'];until=time.monotonic()+180
        while True:
            r=call('/api/jobs/'+job)
            if r['state']!='running':break
            if time.monotonic()>until:raise TimeoutError('Packaged test did not complete')
            time.sleep(.2)
        assert r['state']=='complete',r
        checks=[]
        for row in r['result']['results']:
            expected=e.run(row['parameters']['policy'],truck_count=20,shift_min=360)
            keys=['total_tons','coal_tons','spoil_tons','swap_count','swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','minimum_soc_pct','unreturned_trucks']
            equal=all(row['kpi'].get(k)==expected['kpi'].get(k) for k in keys)
            assert equal,row['parameters']['policy']
            assert row['audit']==expected['audit'] and row['physical_audit']==expected['physical_audit']
            checks.append({'policy':row['parameters']['policy'],'source_executable_production_equal':equal,'audit_equal':True,'total_tons':row['kpi']['total_tons']})
        repriced=call('/api/reprice',{'job_id':job,'cost_parameters':{'turnover_slot_fee_per_hour':4}})
        assert repriced['simulation_rerun'] is False and repriced['derived_from_job']==job
        assert all(a['kpi']==b['kpi'] and a['replay_file']==b['replay_file'] for a,b in zip(repriced['results'],r['result']['results']))
        assert all(x['cost']['total_accounted_cost']==600 for x in repriced['results'])
        out={'model_sha256':actual,'model_matches_research':True,'executable':str(exe),'checks':checks,'repricing_without_new_simulation_verified':True,'passed':True,'production_not_wall_time_compared':True,'server_stopped_after_test':True}
        (W/'results/packaged_app_test.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(out,ensure_ascii=False),flush=True)
    finally:
        process.terminate();process.wait(timeout=20)

if __name__=='__main__':main()
