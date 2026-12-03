"""HTTP contract tests for the separate local V3 UI, never user port 8766."""
from pathlib import Path
import sys,json,threading,time,unittest,urllib.request,urllib.error
from unittest.mock import patch
W=Path(__file__).resolve().parents[1];sys.path.insert(0,str(W))
import server

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        cls.url='http://127.0.0.1:'+str(cls.http.server_port)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
        cls.checks=[]
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join()
        (W/'results/contract_test_report.json').write_text(json.dumps({'schema':'http-contract.v3','checks':cls.checks,'all_passed':all(x['passed'] for x in cls.checks),'port':'ephemeral loopback; user server unchanged'},ensure_ascii=False,indent=2),encoding='utf-8')
    def call(self,path,payload=None):
        data=json.dumps(payload).encode() if payload is not None else None
        req=urllib.request.Request(self.url+path,data=data,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=60) as r:return r.status,json.loads(r.read())
        except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
    def ok(self,name,condition):
        self.checks.append({'name':name,'passed':bool(condition)});self.assertTrue(condition,name)
    def test_overview(self):
        status,d=self.call('/api/overview');self.ok('V3 overview',status==200 and d['version']=='3.0')
        self.ok('29 facilities',len(d['resources']['facilities'])==29)
    def test_charge(self):
        for soc,expected in [(0,75),(20,60),(40,45),(100,0)]:
            status,d=self.call('/api/charge',{'soc_pct':soc});self.ok('charge '+str(soc),status==200 and d['charge_minutes']==expected and d['slot_recovery_from_swap_start_min']==expected+6)
        for soc in [-1,101,float('nan')]:self.ok('invalid SOC '+str(soc),self.call('/api/charge',{'soc_pct':soc})[0]==400)
    def test_route(self):
        status,d=self.call('/api/estimate',{'from_id':'FAC_001','to_id':'FAC_020','truck_type':'dn145','payload_state':'loaded'})
        self.ok('route capacity conversion',status==200 and abs(d['equivalent_energy_kwh_assumed']-8*d['soc_delta_pct'])<1e-8)
        self.ok('incompatible fleet rejected',self.call('/api/estimate',{'distance_km':1,'truck_type':'dn105'})[0]==400)
    def test_job(self):
        status,d=self.call('/api/run',{'policies':['basic','fixed_0p050','ss_ambc','d3qn_mcf'],'replicates':1,'scenario':{'truck_count':20,'shift_min':360},'cost_parameters':{'turnover_slot_fee_per_hour':2},'target_tons':1000})
        self.ok('async accepted',status==202);job=d['job_id']
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            status,j=self.call('/api/jobs/'+job)
            if j['state']!='running':break
            time.sleep(.1)
        self.ok('four strategies complete',j['state']=='complete' and len(j['result']['results'])==4)
        self.ok('full replay and margin fields',all(r['physical_audit']['passed'] and r['audit']['passed'] for r in j['result']['results']))
        self.ok('slot cost and missing price semantics',all(r['cost']['total_accounted_cost']==2*5*5*6 and 'energy_price_per_kwh' in r['cost']['omitted'] for r in j['result']['results']))
        with urllib.request.urlopen(self.url+'/api/export/'+job+'?format=html') as r:html=r.read().decode()
        self.ok('dual audit and SOC in report',all(s in html for s in ['完整执行','操作裕度','到站最低SOC','D3QN','d3qn_mcf']) or all(s in html for s in ['完整执行','操作裕度','到站最低SOC','d3qn_mcf']))
        with urllib.request.urlopen(self.url+'/api/export/'+job+'?format=csv') as r:csv=r.read().decode('utf-8-sig')
        self.ok('CSV matching audit fields','physical_complete_audit_passed' in csv and 'arrival_min_soc_pct' in csv)
        with patch('server.engine',side_effect=AssertionError('Repricing must not invoke the simulator')):
            status,repriced=self.call('/api/reprice',{'job_id':job,'cost_parameters':{'turnover_slot_fee_per_hour':4}})
        self.ok('repricing without rerunning',status==200 and repriced['simulation_rerun'] is False and repriced['derived_from_job']==job)
        self.ok('production and replay unchanged after repricing',all(a['kpi']==b['kpi'] and a['replay_file']==b['replay_file'] for a,b in zip(j['result']['results'],repriced['results'])))
        self.ok('repriced slot cost',all(r['cost']['total_accounted_cost']==4*5*5*6 for r in repriced['results']))

if __name__=='__main__':unittest.main()
