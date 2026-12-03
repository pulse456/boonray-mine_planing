"""Wait for frozen tests, verify, then author Word with bundled dependencies."""
from pathlib import Path
import argparse
import subprocess
import sys
import time
import study as s

BUNDLE=Path('C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime')
PYTHON=BUNDLE/'dependencies/python/python.exe'
NODE=BUNDLE/'dependencies/node/bin/node.exe'
MARK=BUNDLE/'plugins/openai-primary-runtime/plugins/documents/skills/documents/container_tools/mark_artifact_operation_started.mjs'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--wait',action='store_true');args=parser.parse_args()
    while args.wait and not all((s.R/'formal'/f'{case}.json').exists() for case in ['mixed','spoil']):time.sleep(20)
    assert all((s.R/'formal'/f'{case}.json').exists() for case in ['mixed','spoil'])
    subprocess.run([sys.executable,str(s.W/'analyze.py')],check=True,cwd=s.W.parent)
    marker=s.R/'artifact_operation_marked.json'
    if not marker.exists():
        subprocess.run([str(NODE),str(MARK),'--operation-kind','create','--expected-output-count','1','--output-format','docx'],check=True,cwd=s.W.parent)
        s.write(marker,{'operation':'create','count':1,'format':'docx'})
    subprocess.run([str(PYTHON),str(s.W/'build_report.py')],check=True,cwd=s.W.parent)
    print('Word generated; render and inspect all page PNGs before delivery.',flush=True)


if __name__=='__main__':main()
