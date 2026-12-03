"""Packaged renderer with the user's native Windows Poppler override."""
from pathlib import Path
import os,sys,runpy,subprocess
import pdf2image
P=Path(__file__).resolve().parent
pop=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin'
assert (pop/'pdfinfo.exe').exists() and (pop/'pdftoppm.exe').exists()
info=pdf2image.pdfinfo_from_path;convert=pdf2image.convert_from_path
def native_info(*args,**kwargs):kwargs.setdefault('poppler_path',str(pop));return info(*args,**kwargs)
def native_convert(*args,**kwargs):kwargs.setdefault('poppler_path',str(pop));return convert(*args,**kwargs)
pdf2image.pdfinfo_from_path=native_info;pdf2image.convert_from_path=native_convert
original_popen_init=subprocess.Popen.__init__
def native_process_init(self,*args,**kwargs):
 if kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'):kwargs.setdefault('errors','replace')
 original_popen_init(self,*args,**kwargs)
subprocess.Popen.__init__=native_process_init
os.environ['PATH']=str(Path('C:/Program Files/LibreOffice/program'))+os.pathsep+os.environ.get('PATH','')
renderer=Path('C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1112.11217/skills/documents/render_docx.py')
assert 'Path(user_profile).resolve().as_uri()' in renderer.read_text(encoding='utf8')
sys.argv=[str(renderer),str(P/'研究扩展综合分析报告_20261118.docx'),'--output_dir',str(P/'report_render'),'--emit_pdf']+sys.argv[1:]
runpy.run_path(str(renderer),run_name='__main__')
