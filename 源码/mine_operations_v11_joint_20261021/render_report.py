"""Packaged DOCX renderer with native Windows Poppler (not .cmd wrappers)."""
from pathlib import Path
from functools import partial
import importlib.util
import sys

skill=Path('C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1015.12040/skills/documents')
spec=importlib.util.spec_from_file_location('packaged_renderer',skill/'render_docx.py')
renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
poppler=Path('C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin')
renderer.pdfinfo_from_path=partial(renderer.pdfinfo_from_path,poppler_path=str(poppler))
renderer.convert_from_path=partial(renderer.convert_from_path,poppler_path=str(poppler))
if __name__=='__main__':renderer.main()
