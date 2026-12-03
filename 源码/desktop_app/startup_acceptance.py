"""Exercise repeated packaged launches without changing project or replay data."""
import time,sys,traceback
from PySide6.QtCore import QProcess
from core import write,sha


def verify_startup(window,app,target):
    before={str(p):sha(p) for p in window.project.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    def events(ms):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:app.processEvents();time.sleep(.01)
    try:
        initial_slider=window.slider.value();base=app.desktop_instance.activation_count
        for _ in range(2):
            process=QProcess();args=['--project',str(window.project.file),'--view-3d','--replay-minute','0']
            if not getattr(sys,'frozen',False):
                from core import BASE
                args.insert(0,str(BASE/'main.py'))
            process.start(sys.executable,args)
            assert process.waitForStarted(5000)
            until=time.monotonic()+20
            while process.state()!=QProcess.ProcessState.NotRunning and time.monotonic()<until:events(60)
            assert process.state()==QProcess.ProcessState.NotRunning and process.exitCode()==0
            events(400)
        assert app.desktop_instance.activation_count==base+2, f'activation_count={app.desktop_instance.activation_count}, expected={base+2}'
        assert window.slider.value()==initial_slider
        assert all(sha(p)==h for p,h in before.items())
        target.parent.mkdir(parents=True,exist_ok=True);window.grab().save(str(target.with_suffix('.png')))
        write(target,{'passed':True,'packaged':bool(getattr(sys,'frozen',False)),'duplicate_launches':2,
              'duplicate_exit_code':0,'same_primary_window_retained':True,'replay_position_unchanged':True,
              'project_files_unchanged':True,'qml_errors':window.replay_3d.qml_errors,'terrain_display':window.replay_3d.scene.terrain_stats})
        window.close();app.quit()
    except Exception:
        write(target,{'passed':False,'error':traceback.format_exc()});window.close();app.exit(2)
