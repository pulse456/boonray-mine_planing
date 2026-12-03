"""Packaged rasterizer, native Poppler; Word PDF fallback if bundled LO absent."""
from pathlib import Path
from functools import partial
import importlib.util, subprocess, sys

SKILL=Path('C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1020.11127/skills/documents')
spec=importlib.util.spec_from_file_location('packaged_renderer',SKILL/'render_docx.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
poppler='C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin'
r.pdfinfo_from_path=partial(r.pdfinfo_from_path,poppler_path=poppler)
r.convert_from_path=partial(r.convert_from_path,poppler_path=poppler)

def word_convert(doc_path,user_profile,convert_tmp_dir,stem,verbose):
    target=str(Path(convert_tmp_dir)/(stem+'.pdf'))
    script=Path(__file__).parent/'export_word_pdf.ps1'
    proc=subprocess.run(['powershell.exe','-NoProfile','-File',str(script),'-InputDocx',str(Path(doc_path).absolute()),'-OutputPdf',target],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
    if proc.returncode:raise RuntimeError(str(proc.stdout)+'\n'+str(proc.stderr))
    if verbose:print(proc.stdout)
    return target,'Word native PDF exporter; packaged renderer and bundled Poppler rasterization'

def no_bundled_lo():
    raise FileNotFoundError('Windows dependency bundle has no LibreOffice; desktop LibreOffice is not used')

if __name__=='__main__':
    # First diagnose the packaged LO path without using an unbundled installation.
    r._resolve_soffice=no_bundled_lo
    try:r.main()
    except FileNotFoundError as exc:
        print(str(exc),flush=True)
        r.convert_to_pdf=word_convert
        r.main()
