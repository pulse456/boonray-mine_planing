from pathlib import Path
import json,subprocess,sys,time
W=Path(__file__).resolve().parent
if __name__=='__main__':
    for stage in ['old_basic','new_benchmark','new_fleet','new_resources']:
        if (W/'results'/stage/'completed.json').exists():continue
        (W/'results/pipeline_progress.json').write_text(json.dumps({'stage':stage,'started_epoch':time.time()}),encoding='utf-8')
        result=subprocess.run([sys.executable,str(W/'run_supplement.py'),'--stage',stage,'--workers','6'])
        if result.returncode:raise SystemExit(result.returncode)
    (W/'results/pipeline_progress.json').write_text(json.dumps({'all_completed':True,'finished_epoch':time.time()}),encoding='utf-8')
