"""Engineering-only checks, never combined with formal experiment samples."""
from pathlib import Path
import json,time
from operations_engine import OperatingEngine
W=Path(__file__).resolve().parent
def main():
    e=OperatingEngine();rows=[]
    for n,factor in [(100,1.),(100,.9),(220,1.)]:
        for policy in ['basic','fixed_0p050','ss_ambc','d3qn_mcf']:
            began=time.time();r=e.run(policy,truck_count=n,energy_factor=factor,executed_energy_factor=1.,include_log=True)
            if factor==1 and not r['audit']['passed']:
                print(json.dumps({'engineering_failure':r['audit'],'params':r['parameters']}),flush=True)
            row={'parameters':r['parameters'],'audit':r['audit'],'tons':r['kpi']['total_tons'],'swaps':r['kpi']['swap_count'],'charge_min_mean':r['kpi']['charging_minutes_mean'],'unreturned':r['kpi']['unreturned_trucks'],'arrival_soc_min':r['kpi']['swap_arrival_soc_min_pct'],'seconds':time.time()-began}
            rows.append(row);print(json.dumps(row),flush=True)
            (W/'results/engineering_full_shift_pilot.json').write_text(json.dumps({'scope':'engineering only; tentative 20%-to-full 60-min reference','rows':rows},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
