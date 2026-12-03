"""Verify from a saved relocation replay and capture the actual packaged 3D views."""
import traceback

from PySide6.QtTest import QTest

from core import sha, write
from shovel_mobility import shift_audit


def verify(w,app,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    files={item:sha(item) for item in w.project.root.rglob('*') if item.is_file() and item.name!='.desktop.lock'}
    try:
        entry=next(i for i,row in enumerate(w.rows) if row['kpi'].get('shovel_moves'))
        w.run_select.setCurrentIndex(entry)
        w.tabs.setCurrentIndex(3)
        w.replay_views.setCurrentIndex(0)
        w.resize(1500,1000)
        w.toggle_3d_focus()
        QTest.qWait(550)
        v=w.replay_3d
        root=v.quick.rootObject()
        assert root and not v.qml_errors,v.qml_errors
        schedule=w.replay['scenario']['shovel_motion']
        assert len(schedule)>=3 and not shift_audit(w.replay)
        assert w.result['audit']['passed']
        fid=max(schedule,key=lambda f:sum(m['distance_m'] for m in schedule[f]['moves']))
        row=schedule[fid]
        moves=row['moves']
        v.labels.setChecked(False)
        v.scene.selectFacility(fid);v.camera('facility')
        initial=dict(v.scene._selected_facility)
        for name,val in dict(distance=13.5,pitch=-36,panY=initial['y']+.8).items():
            root.setProperty(name,val)

        def capture(name):
            QTest.qWait(680)
            root.updateLabels()
            QTest.qWait(280)
            target_file=target.with_name(name+'.png')
            assert w.grab().save(str(target_file))

        w.seek_replay_time(0)
        capture('01_电铲微移前')
        move=moves[-1]
        w.seek_replay_time((move['start_min']+.5*move['distance_m']/move['speed_m_min'])*60)
        assert v.scene._selected_facility['relocating']
        assert any(a['facility']==fid for a in v.scene._motion_paths)
        capture('02_电铲移位中')
        w.seek_replay_time((move['end_min']+.5)*60)
        assert not v.scene._selected_facility['relocating']
        assert v.scene._selected_facility['displaced']>1.
        assert (initial['x'],initial['z'])!=(v.scene._selected_facility['x'],v.scene._selected_facility['z'])
        capture('03_电铲移动到新铲位')
        v.camera('yard')
        yard=v.scene._swap_yard
        assert root.property('cameraMode')=='yard' and yard['slots']==5
        stations=[{k:f[k] for k in ('id','x','y','z','yardSlot')} for f in v.scene._all_fac if 'yardSlot' in f]
        assert len({(f['x'],f['z']) for f in stations})==5
        # Seek to a genuine swap or queue frame, falling back to an empty site preview.
        bay_frame=next((float(tr['start']+tr['end'])*30 for tr in w.replay['trace_segments']
                        if tr['state']=='swapping' and tr['target_id'] in {f['id'] for f in stations}),None)
        if bay_frame is not None:w.seek_replay_time(bay_frame)
        if bay_frame is not None:
            assert any(r.get('inYard') and r['state']=='swapping' for r in v.scene._vehicles)
        capture('04_开放式换电场_五个独立工位')
        root.setProperty('pitch',-33)
        root.setProperty('distance',21.)
        capture('05_开放式换电场_侧面近景')
        assert not v.qml_errors and all(sha(p)==digest for p,digest in files.items())
        outcome=dict(passed=True,app=app.applicationVersion(),facility=fid,start=initial,
                     events=moves,stations=stations,layout=v.scene._yard_layout,swap_shown=bay_frame is not None)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(target,outcome)
    w.close();app.exit(0 if outcome['passed'] else 1)
