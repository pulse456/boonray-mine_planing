"""Render with the managed document skill and the native Windows Poppler path."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import pdf2image

P=Path(__file__).resolve().parent
pop=Path.home()/".cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin"
render=Path("C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1117.11355/skills/documents/render_docx.py")
assert (pop/"pdfinfo.exe").exists() and (pop/"pdftoppm.exe").exists()
assert ".as_uri()" in render.read_text(encoding="utf8")
info=pdf2image.pdfinfo_from_path
convert=pdf2image.convert_from_path


def native_info(*args,**kwargs):
    return info(*args,**{"poppler_path":str(pop),**kwargs})


def native_convert(*args,**kwargs):
    return convert(*args,**{"poppler_path":str(pop),**kwargs})


pdf2image.pdfinfo_from_path=native_info
pdf2image.convert_from_path=native_convert
original=subprocess.Popen.__init__


def process_init(self,*args,**kwargs):
    if kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding"):
        kwargs.setdefault("errors","replace")
    original(self,*args,**kwargs)


subprocess.Popen.__init__=process_init
os.environ["PATH"]=str(Path("C:/Program Files/LibreOffice/program"))+os.pathsep+os.environ.get("PATH","")
sys.argv=[str(render),str(P/"矿区交通组织与分轴轮胎费用分析报告.docx"),
          "--output_dir",str(P/"report_render"),"--emit_pdf","--verbose"]
runpy.run_path(str(render),run_name="__main__")
