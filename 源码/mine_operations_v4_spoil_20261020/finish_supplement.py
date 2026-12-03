"""Finish analysis and rendering after all archived runs exist; publication is manual."""
from pathlib import Path
import json,subprocess,sys,time
W=Path(__file__).resolve().parent;RUNTIME=Path(r'C:\Users\pulse\.cache\codex-runtimes\codex-primary-runtime')
PY=RUNTIME/'dependencies/python/python.exe';NODE=RUNTIME/'dependencies/node/bin/node.exe'
MARK=RUNTIME/'plugins/openai-primary-runtime/plugins/documents/skills/documents/container_tools/mark_artifact_operation_started.mjs'

def step(name,command):
    (W/'qa/progress.json').write_text(json.dumps({'step':name,'epoch':time.time()}),encoding='utf-8')
    print(name,flush=True);subprocess.run([str(x) for x in command],check=True)

if __name__=='__main__':
    (W/'qa').mkdir(exist_ok=True)
    while not all((W/'results'/s/'completed.json').exists() for s in ['old_basic','new_benchmark','new_fleet','new_resources']):time.sleep(5)
    step('verify_frozen_case',[sys.executable,W/'verify_case.py'])
    step('verify_formal_archives',[sys.executable,W/'validate_archives.py'])
    step('analyze_paired_results',[sys.executable,W/'analyze_supplement.py'])
    if not (W/'qa/marker_done.json').exists():
        step('artifact_start',[NODE,MARK,'--operation-kind','create','--expected-output-count','1','--output-format','docx'])
        (W/'qa/marker_done.json').write_text(json.dumps({'done':True}),encoding='utf-8')
    step('build_report',[PY,W/'build_supplement_report.py'])
    step('render_report',[PY,W.parent/'mine_operations_v3_20261020/render_report.py',W/'delivery/纯剥离工况与Basic压力测试补充报告.docx','--output-dir',W/'qa/render'])
    (W/'qa/progress.json').write_text(json.dumps({'step':'ready_for_all_page_visual_inspection','epoch':time.time()}),encoding='utf-8')
