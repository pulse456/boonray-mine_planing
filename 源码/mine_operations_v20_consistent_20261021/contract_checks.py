"""Deterministic engineering contracts, not mining comparison experiments."""
from types import SimpleNamespace
import math,random
import experiment as e

def main():
    e.init()
    from consistent_dispatch import IntentMCF,ConsistentDecoder as ArrivalDecoder
    m=IntentMCF.__new__(IntentMCF)
    m.base=SimpleNamespace(shift_min=1260,stations=[SimpleNamespace(full_battery_ready=[0]*5)])
    m._pressure={};m._soft=[];m._evaluations=0;m._score_calls=0
    s=SimpleNamespace(now=0.,end=1260.,shift_end=1260.,resources={'L':0.,'D':0.},
       stations={'B':[[0.]*5,0.]},force_swap_soc=31.2643,preventive_swap_soc=50.,reserve_soc=21.5808,
       swap_minutes=6.,charge=lambda soc:75*(1-soc/100),load_minutes={'L':4.},unload_minutes={'D':2.},
       catalog=[('transport','L','D'),('swap','B')],route=lambda a,b,p:(5.,3.))
    m.config=SimpleNamespace(force_swap_soc=31.2643)
    m.shovel_by_id={'L':SimpleNamespace(material='spoil')}
    d=ArrivalDecoder(s,{'L':(),'D':(),'B':()})
    truck=SimpleNamespace(truck_id='T',loc_id='X',soc=45.,home_parking_id='H')
    results={}
    for a in [('transport','L','D'),('swap','B')]:
        v=m.evaluate(d,truck,a,0.)
        assert v['predicted_productions']==2
        option=dict(v,kind=a[0],task_id=repr(a))
        score,chains,state=m.common_evaluation([(truck,option)],d)
        assert math.isclose(score,-v['cost'],abs_tol=1e-9),(score,v['cost'])
        results[a[0]]=dict(two_production_previews=True,single_and_joint_objective_equal=True)
    # Known overlap example with two simultaneous soft intervals.
    m._pressure={'L':([1.,3.,5.,7.],[0.,2.,6.,8.],[1.,2.,1.,0.])}
    rng=random.Random(29019)
    for _ in range(500):
        a,b=sorted([rng.uniform(-2,10),rng.uniform(-2,10)])
        direct=sum(max(0,min(b,y)-max(a,x)) for x,y in [(1,5),(3,7)])
        assert math.isclose(direct,m.overlap_integral('L',a,b),abs_tol=1e-10)
    # Inserting an early arrival must not be delayed behind a late reservation.
    state=d.clone();state[0]['L']=54.;state[0][('intervals','L')]=((50.,54.),)
    v=d.action(('transport','L','D'),'X',80.,0.,'H',state,commit=True)
    assert v['service_start']==54.
    e.write(e.R/'contracts.json',dict(passed=True,objective_contracts=results,
      overlap_integral_equivalent=True,append_calendar_contract=True,structural_only=True))
    print('All deterministic contracts passed')

if __name__=='__main__':main()


