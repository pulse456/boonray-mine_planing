"""Required interface, isolation and deterministic checks, not research trials."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import argparse
import json
import study as s


def worker(case):
    s.init(case)
    import meta_search as ms
    import joint_simulator
    from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher as MCF
    checks=[]
    captured=[]
    original=ms.MetaDispatcher.clear_batch
    class Private(dict):
        def __getitem__(self,k):
            if k in ['arrival','executed_route_soc_pct']:raise AssertionError('Private future field used')
            return super().__getitem__(k)
    def guarded(self,trucks,now):
        before=(len(self.base.trace_segments),len(self.base.reservations),
                [(t.truck_id,t.loc_id,t.soc) for t in trucks],
                [(x.station_id,x.service_available_at,list(x.full_battery_ready)) for x in self.base.stations])
        route_factor=joint_simulator.route_factor
        def forbidden(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Future execution draw used')
            return route_factor(seed,route,field,scenario,depart)
        pending=self.base.pending_swap_arrivals
        self.base.pending_swap_arrivals={k:Private(v) for k,v in pending.items()}
        joint_simulator.route_factor=forbidden
        services={name:getattr(self.base,name) for name in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def no_service(*args,**kwargs):raise AssertionError('Future service draw used')
        for name in services:setattr(self.base,name,no_service)
        try:
            if not captured:captured.append(self.snapshot(trucks[:3],now))
            result=original(self,trucks,now)
        finally:
            self.base.pending_swap_arrivals=pending
            joint_simulator.route_factor=route_factor
            for name,value in services.items():setattr(self.base,name,value)
        after=(len(self.base.trace_segments),len(self.base.reservations),
               [(t.truck_id,t.loc_id,t.soc) for t in trucks],
               [(x.station_id,x.service_available_at,list(x.full_battery_ready)) for x in self.base.stations])
        assert before==after,'Search mutated live physical state'
        return result
    ms.MetaDispatcher.clear_batch=guarded
    for algorithm in s.ALGORITHMS:
        config=s.candidates(algorithm)[0]
        r=s.run_job({'policy':algorithm,'seed':20880011,'config':config,'shift':120,'stage':'engineering'})
        assert r['kpi']['mcf_solver_calls']==0
        assert r['kpi']['meta_evaluations']>0
        assert r['audit']['passed'],r['audit']
        checks.append({'test':'short shift and poisoned planning','algorithm':algorithm,
                       'passed':True,'tons':r['kpi']['total_tons'],'evaluations':r['kpi']['meta_evaluations']})
    ms.MetaDispatcher.clear_batch=original
    # Budget increases share the same start and randomness, retaining incumbents.
    snapshot=captured[0]
    for algorithm in s.ALGORITHMS:
        cfg=s.candidates(algorithm)[0]
        small,d1=ms.solve(snapshot,snapshot.trucks,dict(cfg,evaluation_budget=128),20880021)
        large,d2=ms.solve(snapshot,snapshot.trucks,dict(cfg,evaluation_budget=512),20880021)
        assert d2['best_score']>=d1['best_score']-1e-9
        again,d3=ms.solve(snapshot,snapshot.trucks,dict(cfg,evaluation_budget=512),20880021)
        assert (large,d2)==(again,d3)
        checks.append({'test':'budget incumbent and exact deterministic search','algorithm':algorithm,
                       'passed':True,'small':d1['best_score'],'large':d2['best_score']})
    # Complete-shift check for each independent algorithm and fixed-window wiring.
    for algorithm in s.ALGORITHMS+['basic','fixed_1min','ss_ambc_b']:
        config=s.candidates(algorithm)[0] if algorithm in s.ALGORITHMS else None
        r=s.run_job({'policy':algorithm,'seed':20880031,'config':config,'stage':'engineering_full'})
        checks.append({'test':'full shift','algorithm':algorithm,'audit_passed':r['audit']['passed'],
                       'tons':r['kpi']['total_tons'],'mcf_calls':r['kpi']['mcf_solver_calls']})
    s.write(s.R/'engineering'/f'{case}.json',{'checks':checks,'passed':True})
    return {'case':case,'checks':checks}


def main():
    with ProcessPoolExecutor(max_workers=1) as p1,ProcessPoolExecutor(max_workers=1) as p2:
        futures=[p1.submit(worker,'mixed'),p2.submit(worker,'spoil')]
        results=[f.result() for f in futures]
    s.write(s.R/'engineering.json',{'passed':True,'cases':results})
    print(json.dumps(results),flush=True)


if __name__=='__main__':main()
