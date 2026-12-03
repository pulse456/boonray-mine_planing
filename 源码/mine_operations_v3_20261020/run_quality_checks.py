"""Archive the actual test-run output, not a hand-written success flag."""
from pathlib import Path
import sys,subprocess,json,hashlib
W=Path(__file__).resolve().parent

def main():
    command=[sys.executable,'-m','unittest','discover','-s',str(W/'tests'),'-v']
    done=subprocess.run(command,cwd=W,text=True,capture_output=True,encoding='utf-8',errors='replace')
    report={'command':command,'exit_code':done.returncode,'stdout':done.stdout,'stderr':done.stderr,'test_source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((W/'tests').glob('test_*.py'))},'all_passed':done.returncode==0}
    (W/'results/quality_suite.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(done.stderr,flush=True)
    assert done.returncode==0

if __name__=='__main__':main()
