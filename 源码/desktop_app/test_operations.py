"""Contracts for recommendation, safe recovery and explicit resource selection."""
from copy import deepcopy
from pathlib import Path
import tempfile,unittest,uuid,zipfile,json
from core import Project,read,write,sha,evaluate
from operations import *


class ProductContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).parent/'verification/product_20261116/contracts'
        cls.root.mkdir(parents=True,exist_ok=True)
        cls.project=Project.create(cls.root,'project_'+uuid.uuid4().hex[:8])

    def test_input_and_named_plan(self):
        p=self.project;s=deepcopy(p.meta['scenario']);mine=read(p.model_dir()/'mine.json')
        self.assertTrue(preflight(p,s)['passed'])
        a,b=selected_facilities(mine,s);s['active_shovel_ids']=[f['id'] for f in reversed(a)];s['active_station_ids']=[f['id'] for f in b]
        self.assertTrue(preflight(p,s)['passed'])
        plan=save_plan(p,'当前配置',s);self.assertEqual(plans(p)[0]['id'],plan['id'])
        s['active_shovel_ids'][0]='missing';self.assertFalse(preflight(p,s)['passed'])

    def test_directed_disconnect_and_cost_gap(self):
        p=self.project;minefile=p.model_dir()/'mine.json';data=minefile.read_bytes();mine=json.loads(data)
        try:
            # Closed segments cannot be treated as bidirectional.
            for segment in mine['segments']:segment['direction']='closed'
            write(minefile,mine);self.assertFalse(preflight(p,p.meta['scenario'])['passed'])
        finally:minefile.write_bytes(data)
        self.assertTrue(cost_coverage({'energy_price_per_kwh':1}))
        self.assertFalse(cost_coverage({key:0 for key in COST_KEYS}))
        with self.assertRaises(ValueError):cost_coverage({'vehicle_fee_per_hour':float('nan')})

    def test_candidates_and_signature(self):
        p=self.project;s=deepcopy(p.meta['scenario'])
        candidates=build_candidates(s,[80,100],[10],[5],[4,5]);self.assertEqual(len(candidates),4)
        with self.assertRaises(ValueError):build_candidates(s,list(range(1,38)),[10],[5],[5])
        sig=computation_signature(p,s);s['seed']+=1;self.assertNotEqual(sig,computation_signature(p,s))

    def test_standard_task_import(self):
        from data_intake import export_template,import_tasks,FIELDS
        p=self.project;file=self.root/'synthetic_tasks.csv';export_template(file)
        with file.open('a',encoding='utf-8',newline='') as f:
            w=csv.writer(f)
            w.writerow(['EXAMPLE-001','T1','2026-11-16T08:00:00+08:00','2026-11-16T08:30:00+08:00','A','B','loaded',2,70,80])
            w.writerow(['EXAMPLE-002','T1','2026-11-16T08:00:00+08:00','2026-11-16T08:30:00+08:00','A','B','loaded',2,70,80])
            w.writerow(['EXAMPLE-003','T1','2026-11-16T08:00:00','2026-11-16T08:30:00','A','B','loaded',2,70,60])
        before=sha(p.model_dir()/'query_joint_shrinkage_100.json');result=import_tasks(p,file)
        self.assertEqual(result['accepted'],2);self.assertEqual(result['excluded_count'],2)
        self.assertEqual(result['quality_counts']['NET_SOC_RISE'],1)
        self.assertEqual(sha(p.model_dir()/'query_joint_shrinkage_100.json'),before)

    def test_project_path_containment(self):
        with self.assertRaises(ValueError):self.project.path('../outside.json')
        with self.assertRaises(ValueError):self.project.path('C:/outside.json')

    def test_live_job_guard_and_interrupted_recovery(self):
        import os
        from core import process_identity
        p=self.project;j=p.new_job('qa_guard',{})
        path=p.root/'jobs'/f'{j["id"]}.json'
        j.update(state='running',worker_pid=os.getpid(),process_identity=process_identity(os.getpid()));write(path,j)
        with self.assertRaisesRegex(ValueError,'仍在运行'):Project(p.file)
        j['process_identity']='expired_identity';write(path,j)
        Project(p.file)
        self.assertEqual(read(path)['state'],'interrupted')

    def test_runtime_new_facility_and_legacy_direction(self):
        # Only build resource objects, no new simulation or policy training.
        p=self.project;file=p.model_dir()/'mine.json';original=file.read_bytes()
        try:
            mine=read(file);new=deepcopy(next(f for f in mine['facilities'] if f['type']=='coal_shovel'))
            new.update(id='QA_NEW_SHOVEL',label='新增电铲验收',operating_profile=dict(loading_min=3.7,empty_factor=1.,loaded_factor=1.04))
            mine['facilities'].append(new);write(file,mine)
            s=deepcopy(p.meta['scenario']);s['active_shovel_ids']=[f['id'] for f in mine['facilities'] if 'shovel' in f['type']][:9]+[new['id']]
            s['active_station_ids']=[f['id'] for f in mine['facilities'] if f['type']=='swap_station'][:5]
            from worker import setup
            setup(p.meta['case'],p,p.current_revision,s)
            import sys
            from types import SimpleNamespace
            resources=sys.modules['src.simulator'].SmallScaleSimulator.make_shovels(SimpleNamespace(scenario={'shovel_count':10,'loading_time_factor':1.}))
            found=next(r for r in resources if r.shovel_id==new['id'])
            self.assertAlmostEqual(found.loading_min,3.7)
        finally:file.write_bytes(original)

    def test_backup_restore_and_traversal(self):
        p=self.project;archive=self.root/('backup_'+uuid.uuid4().hex[:8]+'.zip');backup_project(p,archive)
        restored=restore_backup(archive,self.root,'restored_'+uuid.uuid4().hex[:8])
        self.assertEqual(sha(restored.parent/'models/mine.json'),sha(p.root/'models/mine.json'))
        with self.assertRaises(ValueError):restore_backup(archive,self.root,restored.parent.name)
        bad=self.root/'unsafe.zip'
        with zipfile.ZipFile(bad,'w') as z:
            z.writestr('../bad.txt','x');z.writestr('_backup_manifest.json',json.dumps({'schema':'project-backup.v1','files':{'../bad.txt':hashlib.sha256(b'x').hexdigest()}}))
        with self.assertRaises(ValueError):restore_backup(bad,self.root,'unsafe_target')
        self.assertFalse((self.root/'unsafe_target').exists())

    def test_failed_runs_and_targets_never_hidden(self):
        p=self.project;s=p.meta['scenario'];all_costs={key:1 for key in COST_KEYS}
        c=new_campaign(p,[s],[20916001,20916002],all_costs,{'coal_tons':100})
        fixture=dict(run_id='contract_'+uuid.uuid4().hex[:8],result_identity='fixture',audit={'passed':True},parameters=s,
                     kpi=dict(total_tons=1000,coal_tons=200,spoil_tons=800,empty_distance_km=20,swap_count=1,avg_shovel_utilization_pct=60,swap_queue_min=0,
                              swap_arrival_soc_min_pct=22,equivalent_energy_kwh_assumed=200,distance_km_by_type={'dn145':20}))
        for row in c['rows']:
            r=deepcopy(fixture);r['run_id']='contract_'+uuid.uuid4().hex[:8];r['computation_signature']=row['signature']
            write(p.root/'runs'/r['run_id']/'result.json',r);row.update(state='succeeded',run_id=r['run_id'])
        out=compare_campaign(p,c);self.assertEqual(out['recommended_candidate'],0)
        c['rows'][1]['state']='failed';out=compare_campaign(p,c)
        self.assertIsNone(out['recommended_candidate']);self.assertEqual(out['summaries'][0]['expected'],2)
        c['rows'][1]['state']='succeeded';c['costs']={'energy_price_per_kwh':1}
        self.assertIsNone(compare_campaign(p,c)['recommended_candidate'])
        c['costs']=all_costs;c['targets']={'coal_tons':300}
        self.assertIsNone(compare_campaign(p,c)['recommended_candidate'])


if __name__=='__main__':unittest.main()
