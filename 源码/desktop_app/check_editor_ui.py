from pathlib import Path
import time
from PySide6.QtWidgets import QApplication,QMessageBox
from core import Project,DEFAULT_PROJECTS,read,write
from ui import MainWindow


def main():
    app=QApplication([]);folder=DEFAULT_PROJECTS/'工程验收/编辑界面验收'
    p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
    window=MainWindow();window.open_project(p.file);window.tabs.setCurrentIndex(4);window.show();app.processEvents()
    errors=[];QMessageBox.warning=lambda *a:errors.append(str(a[-1]))
    editor=window.editor;editor.reset_draft()
    current=len(editor.source['nodes']);editor.node_id.setText('UI_NODE');editor.node_x.setValue(-1000);editor.node_y.setValue(-2000);editor.node_apply(True)
    assert len(editor.source['nodes'])==current+1
    editor.undo();assert len(editor.source['nodes'])==current
    editor.redo();assert len(editor.source['nodes'])==current+1
    editor.nodes.setCurrentIndex(editor.nodes.findData('UI_NODE'));editor.delete_node()
    first=editor.source['facilities'][0]['id'];editor.facilities.setCurrentIndex(editor.facilities.findData(first))
    editor.fac_label.setText('界面修订电铲');editor.facility_apply(False)
    editor.note.setText('原生界面编辑、检查与版本发布验收')
    def wait():
        deadline=time.monotonic()+90
        while window.process and time.monotonic()<deadline:app.processEvents();time.sleep(.03)
        app.processEvents();assert not window.process and not errors,errors
    editor.check();wait();assert '检查通过' in editor.summary.text()
    old_revision=window.project.current_revision;editor.publish();wait();assert window.project.current_revision==old_revision+1
    assert '界面修订电铲' in [f['label'] for f in window.mine['facilities']]
    window.grab().save(str(Path(__file__).parent/'verification/editor_ui_v2.png'))
    # Switching back changes current routes, not historical files.
    editor.version.setCurrentIndex(editor.version.findData(0));editor.switch_revision();assert window.project.current_revision==0
    editor.version.setCurrentIndex(editor.version.findData(old_revision+1));editor.switch_revision()
    write(Path(__file__).parent/'verification/editor_ui_v2.json',{'passed':True,'native_editor':True,'undo_redo':True,
          'check_job':True,'publish_job':True,'version_switch':True,'project':str(p.file),'errors':errors})
    window.close();app.processEvents();print('Native editor passed')


if __name__=='__main__':main()
