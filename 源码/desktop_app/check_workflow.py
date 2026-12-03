"""Engineering workflow checks only; never reruns archived comparison baselines."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
from core import Project, read,write,evaluate,export_files,sha


def main():
    parent=Path('D:/矿山运营项目/工程验收')
    name=sys.argv[1] if len(sys.argv)>1 else '煤剥混合桌面验收'
    case=sys.argv[2] if len(sys.argv)>2 else 'mixed'
    folder=parent/name
    p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(parent,name,case)
    p.meta['scenario'].update(truck_count=20,shift_min=240.,seed=20880071);p.save()
    checks=[]
    def job(kind,payload):
        j=p.new_job(kind,payload);file=p.root/'jobs'/f'{j["id"]}.json'
        subprocess.run([sys.executable,str(Path(__file__).parent/'main.py'),'--worker',str(file)],check=True)
        data=read(file);assert data['state']=='succeeded',data;checks.append(kind)
        return read(p.root/data['output'])
    mine=read(p.root/'models/mine.json')
    start=next(f['id'] for f in mine['facilities'] if f['type'] in {'coal_shovel','overburden_shovel'})
    end=next(f['id'] for f in mine['facilities'] if f['type'] in {'coal_unload','spoil_dump'})
    route=job('route',{'from_id':start,'to_id':end,'payload_state':'loaded'})
    assert route['points'] and route['segment_ids'] and abs(route['equivalent_energy_kwh_assumed']-route['soc_delta_pct']*8)<1e-9
    result=job('run',{'scenario':p.meta['scenario']})
    assert result['parameters']['policy']=='SS-AMBC'
    assert result['selected_candidate']==('L2' if case=='mixed' else 'S1')
    assert result['joint_noise_spec']['joint_noise_version']=='joint-routine.v1'
    assert result['kpi']['total_tons']>0
    audit=job('audit',{'result_file':f'runs/{result["run_id"]}/result.json'})
    assert audit['matches_saved']
    before=sha(p.root/f'runs/{result["run_id"]}/result.json')
    v=evaluate(result,{'energy_price_per_kwh':1.,'vehicle_fee_per_hour':10.})
    write(p.root/'evaluations'/f'{v["id"]}.json',v)
    assert v['total'] is not None and sha(p.root/f'runs/{result["run_id"]}/result.json')==before
    empty=evaluate(result,{})
    assert empty['total'] is None and empty['eligible'] is False
    bundled=evaluate(result,{'energy_price_per_kwh':100,'swap_service_fee_per_event':20,'swap_fee_includes_energy':True})
    assert 'energy_price_per_kwh' not in bundled['components']
    try:evaluate(result,{'vehicle_fee_per_hour':-1})
    except ValueError:pass
    else:raise AssertionError('negative cost accepted')
    p.meta=read(p.file)
    page,base=export_files(p,result,v,p.root/'reports')
    assert all(base.with_suffix(ext).exists() for ext in ['.html','.csv','.json'])
    reopened=Project(p.file)
    assert reopened.results()[0]['run_id']==result['run_id']
    report={'case':case,'workflow':checks+['reprice','export','reopen'],'project':str(p.file),
      'tons':result['kpi']['total_tons'],'audit_passed':result['audit']['passed'],'run_id':result['run_id'],
      'reprice_preserves_result':True,'route_capacity_consistent':True,'new_baseline_runs':0}
    write(Path(__file__).parent/'verification'/f'{case}_workflow.json',report)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
