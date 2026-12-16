"""Build a native, offline onedir application without altering frozen sources."""
from pathlib import Path
import shutil
import subprocess
import sys
import json,hashlib
from locations import APP_VERSION, SOFTWARE_HOME
from calculation_identity import source_manifest

HERE=Path(__file__).resolve().parent
DEST=Path(sys.argv[sys.argv.index('--destination')+1]).resolve() if '--destination' in sys.argv else SOFTWARE_HOME/'程序'
NAME='矿山运营决策工作台_V'+APP_VERSION.replace('.','_')


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    code_files=['speed_trace.py','lens_check.py','route_lens.py','replay_film.py','work_review.py','core.py','worker.py','worker_io.py','model_runtime.py','mine_editor.py','ui.py','editor_ui.py','main.py','locations.py','view3d.py','terrain_model.py','terrain_patch.py','desktop_instance.py','startup_acceptance.py','update_acceptance.py','interaction_acceptance.py','qml/MineScene.qml','qml/HaulTruck.qml','qml/MineFacility.qml','acceptance3d.py','assets/render/local_fill_20261106.json']
    code_files+=['operations.py','product_ui.py','data_intake.py','product_acceptance.py','product_runtime_acceptance.py']
    code_files+=['operations_insights.py','operations_insights_acceptance.py','bottlenecks.py','research_matrix.py']
    code_files+=['operations_charts.py','operations_charts_acceptance.py','build_recovery_archive.py']
    code_files+=['calculation_identity.py','archived_replay.py','workflow_acceptance.py']
    code_files+=['vehicle_load.py','vehicle_conditions.py','vehicle_conditions_ui.py','vehicle_conditions_acceptance.py',
                 'vehicle_curve_calibration.py','assets/vehicle_curve_evidence.json']
    code_files+=['assets/vehicle_road_evidence.json','assets/vehicle_grade_overlap.json','assets/车辆与工况数据说明.md']
    code_files+=['paper_cost.py','paper_cost_ui.py','paper_cost_acceptance.py',
                 'assets/paper_cost_settings.json','assets/paper_cost_default.json']
    code_files+=['vehicle_grade_trace_ui.py','assets/vehicle_grade_trace_view.json']
    code_files+=['shovel_mobility.py','shovel_runtime.py','swap_yard.py','qml/SwapYard.qml','shovel_yard_acceptance.py']
    code_files+=['resource_decision.py','resource_detail_ui.py','resource_decision_acceptance.py','enrich_resource_archive.py']
    code_files+=['rerun_catalog.py','rerun_matrix_acceptance.py']
    code_files+=['study_ui.py','study_acceptance.py']
    code_files+=['traffic_runtime.py','traffic_replay.py','traffic_acceptance.py','assets/traffic_v5/manifest.json']
    code_files+=['road_traffic.py','traffic_custom.py','road_traffic_acceptance.py']
    code_files+=['incident_plan.py','incident_ui.py','traffic_incidents.py','incident_acceptance.py']
    code_files+=['ordinary_mcf.py','ordinary_mcf_acceptance.py','ordinary_validation.py','build_ordinary_mcf.py','assets/traffic_v5/ordinary_mcf_manifest.json']
    code_files+=['replay_events.py','replay_tables.py','replay_monitor_acceptance.py']
    code_files+=['history_match.py','history_replay.py','history_ui.py','history_acceptance.py',
                 'assets/history_replay/sample.csv','assets/history_replay/sample.json']
    code_files+=['history_batch.py','history_batch_ui.py','history_batch_acceptance.py']
    code_files+=['history_review.py','history_review_ui.py','history_review_acceptance.py','assets/history_replay/review.json']
    code_files+=[p.relative_to(HERE).as_posix() for p in sorted((HERE/'assets/history_replay/batch').glob('*')) if p.is_file()]
    code_files+=['visual_acceptance.py','closeup_acceptance.py','equipment_geometry.py','qml/StructuralBeam.qml','qml/IndustrialMaterials.qml','qml/ElectricShovel.qml','qml/SwapStation.qml']
    code_files+=[str(p.relative_to(HERE)).replace('\\','/') for p in sorted((HERE/'qml/textures').glob('*')) if p.is_file()]
    code_files+=[p.relative_to(HERE).as_posix() for p in sorted((HERE/'assets/study_archive').glob('*')) if p.is_file()]
    (HERE/'assets/calculation_manifest.json').write_text(json.dumps(source_manifest(HERE),indent=2),encoding='utf8')
    code_files+=['assets/calculation_manifest.json','assets/calculation_compatibility.json']
    (HERE/'assets/native_code_manifest.json').write_text(json.dumps({name:hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in code_files},indent=2),encoding='utf8')
    command=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed',
        '--name',NAME,'--distpath',str(DEST),'--workpath',str(HERE/'build/work'),'--specpath',str(HERE/'build'),
        '--paths',str(HERE),'--add-data',str(HERE/'qml')+';qml','--collect-binaries','ortools','--hidden-import','ortools.graph.python.min_cost_flow',
        '--hidden-import','numpy','--hidden-import','scipy.optimize',
        '--hidden-import','scipy._lib.array_api_compat.numpy.fft','--hidden-import','scipy._lib.array_api_compat.numpy.linalg',
        '--collect-submodules','scipy.special','--exclude-module','torch',
        '--exclude-module','pandas','--exclude-module','matplotlib','--exclude-module','PyQt5',
        '--exclude-module','PyQt6','--exclude-module','PySide6.QtWebEngineCore',str(HERE/'main.py')]
    subprocess.run(command,check=True,cwd=HERE)
    app=DEST/NAME
    # Qt on Windows uses the operating system ICU. A Poppler directory in the
    # development PATH can make old PyInstaller collect an incompatible ICU.
    # Do not shadow the Windows component with that unrelated DLL.
    unrelated_icu=app/'_internal/icuuc.dll'
    if unrelated_icu.exists():unrelated_icu.unlink()
    shutil.copytree(HERE/'assets',app/'assets',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    if (HERE/'使用说明.md').exists():shutil.copy2(HERE/'使用说明.md',app/'使用说明.md')
    print(app/(NAME+'.exe'))


if __name__=='__main__':main()
