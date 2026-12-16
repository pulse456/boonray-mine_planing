"""Deterministic framebuffer capture for the Windows acceptance recording."""
import os
from PySide6.QtCore import Qt
def record(w,app,v,root,out):
    test=os.getenv('REPLAY_CONTACT')=='1'
    w.resize(1340,880)
    rev=w.work_review
    assert rev.events
    def pose(yaw,pitch,distance):
        for k,x in dict(yaw=yaw,pitch=pitch,distance=distance).items():root.setProperty(k,x)
    def snap(name,i,full=False):
        if i==0:app.processEvents()
        root.updateLabels()
        if full:
            app.processEvents()
            img=w.grab().toImage()
        else:img=v.quick.grabFramebuffer()
        assert not img.isNull()
        assert img.save(str(out/f'{name}_{i:04d}.jpg'),'JPG',94)
    def frames(count):
        return [0,count//2,count-1] if test else range(count)
    root.setProperty('showLabels',False)
    v.camera('bench')
    for i in frames(40):
        pose(-34+.22*i,-34,v.scene.radius*(.46-.002*i))
        snap('01',i)
    w.review_toggle.click()
    rev.kind.setCurrentIndex(1)
    rev.search.setText('FAC_001')
    rev.go(0)
    rev.loop.setChecked(True)
    t,u,*_=rev.clip()
    # Exercise the same timer boundary and event navigation as normal playback.
    w.play_head=u/6+.2
    import time
    w.play_last=time.monotonic()
    w.advance_replay()
    assert abs(w.replay_time_s-t)<.01
    rev.go(1);rev.go(-1)
    assert rev.clip()[0]==t
    for i in frames(30):
        w.render_replay_at(t+(u-t)*(.34+i*.003))
        snap('menu',i,True)
    rev.loop.setChecked(False)
    rev.kind.setCurrentIndex(0)
    def pick(fid):
        rev.search.setText(fid)
        rev.list.setCurrentIndex(0)
        rev.go(0)
        assert rev.clip()
        return rev.clip()
    for name,fid,n,start,stop in [('02','FAC_001',72,.245,.50),('03','FAC_005',55,.5,.75),('05','FAC_017',90,.01,.99)]:
        t,u,k,tid,loc=pick(fid)
        v.scene.selectVehicle(tid)
        a=v.scene._index[tid]['heading']
        if name=='02':
            w.seek_replay_time(t+.409*(u-t))
            rev.loop.setChecked(True);snap('ui',0,True)
            rev.loop.setChecked(False)
        for i in frames(n):
            f=i/(n-1)
            w.render_replay_at(t+(start+(stop-start)*f)*(u-t))
            if name=='02':pose(a-39-f*17,-22-5*f,7.3)
            if name=='03':pose(a+14+22*f,-57,9)
            if name=='05':pose(a-118+32*f,-21-f*7,7.4)
            snap(name,i)
    w.review_toggle.click()
    w.seek_replay_time(36000)
    truck=next(z for z in v.scene._vehicles if z['state']=='loaded_haul')
    tid=truck['id']
    v.scene.selectVehicle(tid);v.camera('follow')
    a=truck['heading']
    for i in frames(70):
        w.render_replay_at(36000+i*.115)
        pose(-38+i*.43,-29,8.6)
        snap('04',i)
    v.scene.selectVehicle('');v.camera('yard')
    for i in frames(32):
        pose(v.scene.swapYard['heading']-28+i*.53,-45-i*.25,17.8)
        snap('06',i)
    v.camera('pit')
    for i in frames(37):
        pose(-26-i*.17,-32,v.scene.radius*(.61+.006*i))
        snap('07',i)
    assert not v.qml_errors
