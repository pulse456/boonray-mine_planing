"""Bounded staged research run; user-confirmed parameters, no hidden tuning."""
from pathlib import Path
import subprocess,sys
W=Path(__file__).resolve().parent
def run(*args):
    subprocess.run([sys.executable,*map(str,args)],cwd=W,check=True)
def main():
    for stage in ['fleet','grid']:
        run(W/'run_study.py','--stage',stage,'--reference-soc','0','--reference-minutes','75','--workers','6')
    run(W/'select_configurations.py')
    for stage in ['confirmation','crosscheck']:
        run(W/'run_study.py','--stage',stage,'--reference-soc','0','--reference-minutes','75','--workers','6')
if __name__=='__main__':main()
