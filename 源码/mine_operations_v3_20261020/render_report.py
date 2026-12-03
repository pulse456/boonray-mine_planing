"""Render for QA; never use the user's installed LibreOffice.

This Windows runtime has no bundled LibreOffice. First retain canonical renderer
diagnostics, then export with a separate hidden Word instance and bundled Poppler.
The source DOCX is opened read-only and never saved by Word.
"""
from pathlib import Path
import argparse,subprocess,os,hashlib,json
from pdf2image import convert_from_path

RUNTIME=Path(r'C:\Users\pulse\.cache\codex-runtimes\codex-primary-runtime\dependencies')
SKILL=Path(r'C:\Users\pulse\.codex\plugins\cache\openai-primary-runtime\documents\26.1015.12040\skills\documents')

def main():
    p=argparse.ArgumentParser();p.add_argument('docx',type=Path);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args()
    docx=a.docx.resolve();out=a.output_dir.resolve();out.mkdir(parents=True,exist_ok=True)
    before=hashlib.sha256(docx.read_bytes()).hexdigest();attempts=[]
    env=dict(os.environ);env['PATH']=str(RUNTIME/'bin/override')+os.pathsep+str(RUNTIME/'native/poppler/Library/bin')
    # Windows bundle ships no office executable; excluding the desktop PATH
    # prevents the generic Windows renderer from silently selecting user LO.
    for verbose in [False,True]:
        cmd=[str(RUNTIME/'python/python.exe'),str(SKILL/'render_docx.py'),str(docx),'--output_dir',str(out/'packaged')]
        if verbose:cmd.append('--verbose')
        r=subprocess.run(cmd,env=env,text=True,capture_output=True,encoding='utf-8',errors='replace',timeout=60)
        attempts.append({'command':cmd,'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr})
        if r.returncode==0:break
    if not list((out/'packaged').glob('page-*.png')):
        import pythoncom,win32com.client
        pythoncom.CoInitialize();word=None;document=None
        try:
            word=win32com.client.DispatchEx('Word.Application');word.Visible=False;word.DisplayAlerts=0
            document=word.Documents.Open(str(docx),ReadOnly=True,AddToRecentFiles=False,Visible=False)
            document.Repaginate();pages=document.ComputeStatistics(2)
            pdf=out/'report.pdf';document.ExportAsFixedFormat(str(pdf),17,OpenAfterExport=False)
        finally:
            if document is not None:document.Close(False)
            if word is not None:word.Quit(0)
            pythoncom.CoUninitialize()
        images=convert_from_path(str(pdf),dpi=130,poppler_path=str(RUNTIME/'native/poppler/Library/bin'))
        for i,image in enumerate(images,1):image.save(out/f'page-{i}.png')
        assert len(images)==pages,(len(images),pages)
        method='separate hidden Microsoft Word read-only PDF export plus bundled Poppler'
    else:
        images=list((out/'packaged').glob('page-*.png'));pages=len(images);method='packaged renderer'
    assert hashlib.sha256(docx.read_bytes()).hexdigest()==before
    (out/'render_diagnostics.json').write_text(json.dumps({'method':method,'page_count':pages,'source_sha256':before,'source_unchanged':True,'canonical_attempts':attempts,'visual_inspection_required':True},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'pages':pages,'method':method,'output':str(out)},ensure_ascii=False))

if __name__=='__main__':main()
