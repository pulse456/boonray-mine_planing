from pathlib import Path
import time,sys,traceback
from core import write,sha
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import route_lens as rl

def check(w,app,path):
    d=path.parent;d.mkdir(exist_ok=True,parents=True)
    errors=[]
    w.error=lambda e:errors.append(str(e))
    def pump(seconds=.3):
        end=time.monotonic()+seconds
        while time.monotonic()<end:app.processEvents();time.sleep(.01)
    def wait():
        for i in range(700):
            pump(.08)
            if not w.process:break
        assert not w.process and not errors,errors
    try:
        before={p:sha(p) for folder in ['models','runs'] for p in (w.project.root/folder).rglob('*') if p.is_file()}
        w.resize(1540,980);w.tabs.setCurrentIndex(0);pump()
        pan=w.route_panel;l=pan.lens
        w.query_route();wait()
        assert l.rows
        if pan.current not in rl.prefs(w).get('favorites',[]):pan.fav()
        assert pan.current in rl.prefs(w)['favorites']
        l.color.setCurrentIndex(1);l.sel=(len(l.rows)//3,len(l.rows)//2);l.cursor_at(l.sel[1]);pump()
        w.grab().save(str(d/'route.png'))
        original=[(r['v'],r['dt'],r['drop']) for r in l.rows]
        assert l.smooth.isChecked() and l.rows[0]['v_trace'][0][1]==l.rows[-1]['v_trace'][-1][1]==0
        l.smooth.click();pump();w.grab().save(str(d/'raw.png'))
        l.smooth.click();pump()
        assert original==[(r['v'],r['dt'],r['drop']) for r in l.rows]
        count=len(l.rows)
        l.left.setCurrentIndex(l.left.findData('bothV'));pump()
        assert all(r.get('emptyv') and r.get('loadedv') for r in l.rows)
        w.grab().save(str(d/'load.png'))
        l.left.setCurrentIndex(0)
        pan.flip();wait();assert l.rows
        w.tabs.setCurrentIndex(w.product.vehicle_index);pump()
        cond=w.product.vehicle_conditions
        cond.freeze_parameters();cond.inputs['payload_t' if 'payload_t' in cond.inputs else list(cond.inputs)[1]].setValue(72)
        cond.refresh_curves();pump()
        assert cond.speed.comparison
        w.grab().save(str(d/'conditions.png'))
        cond.locate_road();pump();assert l.rows
        w.tabs.setCurrentIndex(3);w.replay_views.setCurrentIndex(0);pump()
        w.review_toggle.click();rev=w.work_review;rev.kind.setCurrentIndex(1)
        for idx,e in enumerate(rev.filtered[:100]):
            if '装载等待' in rl.trip_parts(w,e)[1]:
                rev.list.setCurrentIndex(idx);break
        rev.go(0)
        parts,summary,_,start=rl.trip_parts(w,rev.clip());assert parts and any(r['d']>0 for r in parts)
        rl.mark(w,'测试');t=w.replay_time_s;w.seek_replay_time(t+120);rl.recall(w,0);assert w.replay_time_s==t
        pump();w.grab().save(str(d/'review.png'))
        rl.snapshot(w,str(d/'capture.png'));pump()
        def grab():
            dialog=QApplication.activeModalWidget()
            if dialog:dialog.grab().save(str(d/'trip.png'));dialog.accept()
        QTimer.singleShot(800,grab);rl.trip(w)
        assert (d/'trip.png').exists()
        assert all(sha(p)==h for p,h in before.items())
        assert not errors,errors
        write(path,dict(passed=True,packaged=bool(getattr(sys,'frozen',False)),profile_segments=count,trip=summary,unchanged=len(before),errors=errors))
    except Exception:
        write(path,dict(passed=False,error=traceback.format_exc(),errors=errors))
    w.close();app.quit()
