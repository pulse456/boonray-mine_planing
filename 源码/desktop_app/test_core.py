"""Contracts that protect persisted scenarios, cost accounting and process recovery."""
from pathlib import Path
import os
import threading
import unittest
from core import Project,read,write,evaluate,validate_scenario,process_identity


class Contracts(unittest.TestCase):
    def test_scenario_bounds(self):
        base=dict(truck_count=100,shovel_count=10,station_count=5,battery_packs_per_station=5,shift_min=1260,seed=1)
        for key,value in [('truck_count',1.5),('truck_count',True),('shift_min',float('nan')),('station_count',51),('seed',-1)]:
            with self.assertRaises(ValueError):validate_scenario(dict(base,**{key:value}))
        self.assertEqual(validate_scenario(base),base)

    def test_cost_semantics(self):
        r={'run_id':'test','result_identity':'fixture','audit':{'passed':True},
           'parameters':dict(truck_count=10,shovel_count=2,station_count=1,battery_packs_per_station=5,shift_min=60),
           'kpi':dict(total_tons=100,coal_tons=40,spoil_tons=60,equivalent_energy_kwh_assumed=200,swap_count=3,distance_km_by_type={'dn145':20})}
        self.assertIsNone(evaluate(r,{})['total'])
        self.assertEqual(evaluate(r,{'energy_price_per_kwh':0})['total'],0)
        self.assertEqual(evaluate(r,{'energy_price_per_kwh':100,'swap_service_fee_per_event':2,'swap_fee_includes_energy':True})['total'],6)
        self.assertFalse(evaluate(r,{'vehicle_fee_per_hour':1},{'coal_tons':41})['eligible'])
        with self.assertRaises(ValueError):evaluate(r,{'energy_price_per_kwh':float('inf')})
        r['audit']['passed']=False
        self.assertFalse(evaluate(r,{'vehicle_fee_per_hour':1})['eligible'])

    def test_project_model_and_live_job(self):
        folder=Path('D:/矿山运营项目/工程验收/契约检查')
        p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name)
        j=p.new_job('fixture',{});f=p.root/'jobs'/f'{j["id"]}.json'
        j.update(state='running',worker_pid=os.getpid(),process_identity=process_identity(os.getpid()));write(f,j)
        with self.assertRaisesRegex(ValueError,'仍在运行'):Project(p.file)
        j.update(state='cancelled');write(f,j)
        model=p.root/'models/mine.json';original=model.read_bytes()
        try:
            model.write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'未发布修改'):Project(p.file)
        finally:model.write_bytes(original)
        self.assertEqual(Project(p.file).meta['id'],p.meta['id'])

    def test_atomic_status_under_polling(self):
        file=Path('D:/矿山运营项目/工程验收/status_atomic.json');write(file,{'n':0})
        errors=[]
        def writer():
            try:
                for n in range(100):write(file,{'n':n,'payload':'运行状态'*50})
            except Exception as e:errors.append(e)
        t=threading.Thread(target=writer);t.start()
        while t.is_alive():self.assertIn('n',read(file))
        t.join();self.assertFalse(errors);self.assertEqual(read(file)['n'],99)


if __name__=='__main__':unittest.main()
