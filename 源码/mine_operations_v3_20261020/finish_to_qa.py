"""After all formal stages finish, prepare evidence and rendered report for review.

Never publish before the primary agent has visually inspected the final pages.
"""
from pathlib import Path
import sys,subprocess,json,time
W=Path(__file__).resolve().parent;Q=W/'qa_docx';Q.mkdir(exist_ok=True)
DEPS=Path(r'C:\Users\pulse\.cache\codex-runtimes\codex-primary-runtime\dependencies')
MARKER=Path(r'C:\Users\pulse\.cache\codex-runtimes\codex-primary-runtime\plugins\openai-primary-runtime\plugins\documents\skills\documents\container_tools\mark_artifact_operation_started.mjs')

def status(step):
    (Q/'finish_progress.json').write_text(json.dumps({'step':step,'time_epoch':time.time()}),encoding='utf-8')
    print(step,flush=True)

def run(exe,*args):
    status(str(args[0]));subprocess.run([str(exe),*map(str,args)],cwd=W,check=True)

def main():
    status('waiting_for_all_formal_stages')
    until=time.monotonic()+7200
    while True:
        try:
            ready=all(json.loads((W/f'results/{s}_latest.json').read_text())['complete'] for s in ['benchmark','fleet','grid','confirmation','crosscheck'])
        except (FileNotFoundError,json.JSONDecodeError):ready=False
        if ready:break
        if time.monotonic()>until:raise TimeoutError('Formal stages did not finish')
        time.sleep(5)
    run(sys.executable,W/'analyze_study.py')
    run(sys.executable,W/'build_software.py','--archive-only')
    run(sys.executable,W/'tests/check_packaged_app.py')
    run(sys.executable,W/'verify_release.py')
    marker_file=Q/'artifact_marker_done.json'
    if not marker_file.exists():
        run(DEPS/'node/bin/node.exe',MARKER,'--operation-kind','create','--expected-output-count','1','--output-format','docx')
        marker_file.write_text(json.dumps({'operation':'create','final_docx_count':1}),encoding='utf-8')
    run(DEPS/'python/python.exe',W/'build_report.py')
    run(DEPS/'python/python.exe',W/'render_report.py',W/'delivery/线性充电与资源配置实验分析报告.docx','--output-dir',Q/'render')
    status('qa_ready_requires_all_page_visual_review_before_publish')

if __name__=='__main__':main()
