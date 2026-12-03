"""Bundled renderer with the actual Windows Poppler bin directory."""
from pathlib import Path
from functools import partial
import importlib.util
skill=Path('C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1020.11127/skills/documents')
spec=importlib.util.spec_from_file_location('packaged_docx_renderer',skill/'render_docx.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
poppler='C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin'
r.pdfinfo_from_path=partial(r.pdfinfo_from_path,poppler_path=poppler)
r.convert_from_path=partial(r.convert_from_path,poppler_path=poppler)
if __name__=='__main__':r.main()
