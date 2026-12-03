"""Installed visual acceptance using archived replay, with no new simulation."""
from pathlib import Path
import os,subprocess
from core import DEFAULT_PROJECTS,read,write,sha
from locations import SOFTWARE_HOME


def main():
    exe=SOFTWARE_HOME/'程序/矿山运营决策工作台_三维优化版/矿山运营决策工作台_三维优化版.exe'
    out=Path(__file__).parent/'verification/visual_v31/packaged.json'
    env=dict(os.environ)
    for k in ['PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH']:env.pop(k,None)
    env['PATH']=str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot']
    p=subprocess.run([str(exe),'--project',str(DEFAULT_PROJECTS/'工程验收/三维回放只读验收/project.json'),'--verify-3d',str(out)],cwd=exe.parent,env=env,timeout=75,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,p.returncode
    report=read(out);assert report['passed'] and report['packaged'] and report['focus_view_restore']
    assert report['terrain_display']['horizontal_treads'] and report['terrain_display']['vertical_riser_triangles']>100
    assert report['road_markings']
    report['external_python_paths_removed']=True;write(out,report)
    before=read(out.parent/'preserved_before.json');assert all(sha(p)==h for p,h in before.items())
    print('Installed V3.1 visual acceptance passed; no simulation runs')


if __name__=='__main__':main()
