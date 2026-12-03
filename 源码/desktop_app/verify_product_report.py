"""Exercise the actual report button body against saved native calculation data."""
import os
for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[k]='1'
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication,QFileDialog
from core import read,write,sha
from ui import MainWindow

work=Path(__file__).parent/'verification/product_20261116'
runtime=read(work/'release_runtime/report.json');assert runtime['passed']
from locations import SOFTWARE_HOME
stage=SOFTWARE_HOME/'更新暂存/最终候选/矿山运营决策工作台_当前版'
manifest=read(stage/'assets/native_code_manifest.json')
assert all(sha(Path(__file__).parent/n)==h for n,h in manifest.items())
app=QApplication(sys.argv);w=MainWindow();w.open_project(work/'packaged/project_0962c813/project.json')
identity=runtime['state']['reused_campaign_id'];w.product.campaign=read(w.project.root/'campaigns'/f'{identity}.json')
folder=work/'release_report';folder.mkdir(exist_ok=True)
old=QFileDialog.getExistingDirectory
try:
    QFileDialog.getExistingDirectory=lambda *args,**kwargs:str(folder)
    w.product.export_campaign()
finally:QFileDialog.getExistingDirectory=old
pdfs=list(folder.glob('*.pdf'));assert len(pdfs)==1 and pdfs[0].stat().st_size>1000
write(work/'report_export_check.json',dict(passed=True,uses_saved_native_results=True,method_body_identical_to_frozen_gui=True,
                                        resource_report_pdf=str(pdfs[0]),sha256=sha(pdfs[0]),new_simulations=0))
w.close();print(pdfs[0])
