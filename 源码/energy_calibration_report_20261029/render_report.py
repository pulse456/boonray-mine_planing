from pathlib import Path
import argparse,subprocess,os,hashlib,json,sys
from pdf2image import convert_from_path

RUNTIME=Path(r'C:\Users\pulse\.cache\codex-runtimes\codex-primary-runtime\dependencies')
SKILL=Path(r'C:\Users\pulse\.codex\plugins\cache\openai-primary-runtime\documents\26.1020.11127\skills\documents')
def main():
 p=argparse.ArgumentParser();p.add_argument('docx',type=Path);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args()
 source=a.docx.resolve();out=a.output_dir.resolve();out.mkdir(exist_ok=True,parents=True)
 before=hashlib.sha256(source.read_bytes()).hexdigest();attempts=[]
 env=dict(os.environ);env['PATH']=str(RUNTIME/'bin/override')+os.pathsep+str(RUNTIME/'native/poppler/Library/bin')
 for verbose in [False,True]:
  cmd=[sys.executable,str(SKILL/'render_docx.py'),str(source),'--output_dir',str(out/'packaged')]
  if verbose:cmd.append('--verbose')
  r=subprocess.run(cmd,env=env,text=True,capture_output=True,encoding='utf8',errors='replace',timeout=50)
  attempts.append({'command':cmd,'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr})
  (out/'canonical_attempts.json').write_text(json.dumps(attempts,ensure_ascii=False,indent=2),encoding='utf8')
  if list((out/'packaged').glob('page-*.png')):break
 if list((out/'packaged').glob('page-*.png')):
  pages=len(list((out/'packaged').glob('page-*.png')));method='packaged renderer'
 else:
  pdf=out/'report.pdf'
  cmd=['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(Path(__file__).with_name('export_pdf.ps1')),str(source),str(pdf)]
  r=subprocess.run(cmd,text=True,capture_output=True,encoding='utf8',errors='replace',timeout=100)
  (out/'word_export.log').write_text(r.stdout+'\n'+r.stderr,encoding='utf8')
  if r.returncode or not pdf.exists():raise RuntimeError(r.stdout+'\n'+r.stderr)
  images=convert_from_path(str(pdf),dpi=130,poppler_path=str(RUNTIME/'native/poppler/Library/bin'))
  for i,img in enumerate(images,1):img.save(out/f'page-{i}.png')
  pages=len(images);method='hidden read-only Word PDF export with bundled Poppler'
 assert before==hashlib.sha256(source.read_bytes()).hexdigest()
 result={'pages':pages,'method':method,'source_unchanged':True,'source_sha256':before,'visual_review_required':True}
 (out/'render_diagnostics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(result))
if __name__=='__main__':main()
