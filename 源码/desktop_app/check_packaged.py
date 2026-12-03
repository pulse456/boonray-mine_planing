"""Verify the delivered exe with Python paths removed and a real worker run."""
from pathlib import Path
import json
import os
import subprocess
import sys
from core import Project, read,write,evaluate


def main():
    exe=Path('D:/boonray_desktop/矿山运营决策工作台/矿山运营决策工作台.exe')
    folder=Path('D:/矿山运营项目/工程验收/独立程序验收')
    p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
    p.meta['scenario'].update(truck_count=12,shift_min=180.,seed=20880072);p.save()
    env=dict(os.environ)
    for key in ['PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH']:
        env.pop(key,None)
    env['PATH']=str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot']
    reports=[]
    for kind,payload in [('route',{'from_id':'FAC_005','to_id':'FAC_011','payload_state':'loaded'}),('run',{'scenario':p.meta['scenario']})]:
        j=p.new_job(kind,payload);f=p.root/'jobs'/f'{j["id"]}.json'
        sub=subprocess.run([str(exe),'--worker',str(f)],env=env,cwd=p.root,timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
        saved=read(f);assert sub.returncode==0 and saved['state']=='succeeded',saved
        reports.append(read(p.root/saved['output']))
    actual=reports[1]
    reference=Project('D:/矿山运营项目/工程验收/原生界面操作验收/project.json').results()[0]
    keys=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','swap_arrival_soc_min_pct',
          'empty_distance_km','load_queue_min','dump_queue_min','swap_queue_min','unreturned_trucks']
    assert all(actual['kpi'].get(k)==reference['kpi'].get(k) for k in keys)
    assert actual['audit']==reference['audit']
    v=evaluate(actual,{'energy_price_per_kwh':1.,'vehicle_fee_per_hour':10.})
    write(p.root/'evaluations'/f'{v["id"]}.json',v)
    # The packaged GUI must load and paint without importing the source application.
    image=Path(__file__).resolve().parent/'verification/packaged_window.png'
    sub=subprocess.run([str(exe),'--project',str(p.file),'--ui-check',str(image)],env=env,cwd=p.root,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
    assert sub.returncode==0 and image.exists()
    sub=subprocess.run([str(exe),'--project',str(p.file),'--export-report',str(p.root/'reports')],env=env,cwd=p.root,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
    assert sub.returncode==0
    assert all(list((p.root/'reports').glob('*'+ext)) for ext in ['.pdf','.csv','.json','.html'])
    report={'passed':True,'exe':str(exe),'project':str(p.file),'external_python_paths_removed':True,
            'native_window_rendered':True,'route_query':True,'packaged_final_ssambc_run':True,
            'source_exe_production_equal':True,'audit_equal':True,'tons':actual['kpi']['total_tons'],
            'compared_production_metrics':keys,'native_pdf_and_data_export':True,'new_baseline_runs':0}
    write(Path(__file__).parent/'verification/packaged.json',report)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
