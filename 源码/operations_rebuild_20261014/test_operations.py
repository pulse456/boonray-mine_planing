"""Deterministic checks for analysis, scenario isolation, accounting, and import semantics."""
import unittest,json,math,hashlib
from pathlib import Path
import numpy as np
from operations_engine import OperatingEngine,operating_cost,OperationsSimulator
from calibrate import feature,CELLS

W=Path(__file__).resolve().parent

class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.r={'parameters':{'truck_count':100,'shovel_count':10,'station_count':5,'shift_min':1260},
                'kpi':{'total_tons':200000,'equivalent_energy_kwh_assumed':1000,'swap_count':10,'distance_km_by_type':{'dn145':100,'dn105':200}}}
    def test_absent_prices_not_free_cost(self):
        c=operating_cost(self.r,{})
        self.assertIsNone(c['total_accounted_cost']);self.assertIsNone(c['conditional_net_revenue']);self.assertEqual(len(c['omitted']),6)
    def test_service_fee_does_not_double_count_electricity(self):
        c=operating_cost(self.r,{'energy_price_per_kwh':2,'swap_service_fee_per_event':20,'swap_fee_includes_energy':True})
        self.assertEqual(c['total_accounted_cost'],200);self.assertNotIn('energy_price_per_kwh',c['components'])
    def test_negative_or_nan_price_rejected(self):
        for bad in [-1,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):operating_cost(self.r,{'energy_price_per_kwh':bad})
    def test_aggregate_slice_distance(self):
        r={'payload_state':'loaded','distance_km':1,'hist':{'30':{'a|ab':.5,'b|ba':.3}}}
        g={'a':{'grade_ab_pct':None},'b':{'grade_ab_pct':4}}
        x=feature(r,'30',g)
        self.assertAlmostEqual(x.sum(),1);self.assertAlmostEqual(x[CELLS.index(('loaded','down','ba'))],.3)
    def test_future_demand_hidden_from_repair_ratio(self):
        s=OperationsSimulator.__new__(OperationsSimulator);s.scenario={'energy_factor':.9,'executed_energy_factor':1.}
        self.assertEqual(s.realized_to_planned_soc_ratio,1)
        self.assertAlmostEqual(s.realized_soc_delta(9),10)

class SourceIntegrityTests(unittest.TestCase):
    def test_source_files_unchanged(self):
        sources=json.loads((W/'sources.json').read_text(encoding='utf8'))
        for path,meta in sources.items():self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(),meta['sha256'])

if __name__=='__main__':unittest.main(verbosity=2)
