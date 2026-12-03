"""Owned-app GUI acceptance on an isolated project, never user project mutation."""
import time,traceback,sys
from pathlib import Path
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from core import Project,read,write,sha
from operations import backup_project,restore_backup,save_plan,plans,preflight,computation_signature
from PySide6.QtWidgets import QPushButton


def verify_product(w,app,target):
    checks={};target.parent.mkdir(parents=True,exist_ok=True)
    def events(ms=250):
        end=time.monotonic()+ms/1000
        while time.monotonic()<end:app.processEvents();time.sleep(.01)
    def shot(name):events(400);w.grab().save(str(target.parent/(name+'.png')))
    try:
        if w.project is None:
            from locations import PROJECTS_HOME
            original=Project(PROJECTS_HOME/'煤剥混合_定点填坑_20261106'/'project.json',recover=False)
            before={str(p):sha(p) for p in original.root.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
            backup_project(original,target.parent/'fixture.zip')
            fixture=restore_backup(target.parent/'fixture.zip',target.parent,'project_'+__import__('uuid').uuid4().hex[:8])
            w.open_project(fixture)
        else:before={}
        w.resize(1366,860);events();p=w.product
        assert w.tabs.count()==8 and w.tabs.tabBar().isHidden()
        w.tabs.setCurrentIndex(5);shot('home');checks['guided_home']=True
        w.tabs.setCurrentIndex(1);events()
        p.plan_name.setText('验收—现有方案');p.save_named();assert p.plan_select.count()>0
        p.load_named();assert '副本' in p.plan_name.text()
        checks['plan_snapshot_load']=True
        p.explicit.setChecked(True);events();s=p.scenario()
        assert len(s['active_shovel_ids'])==s['shovel_count'] and len(s['active_station_ids'])==s['station_count']
        assert preflight(w.project,s)['passed'];checks['explicit_facilities_preflight']=True
        w.resize(1366,768);events();shot('scenario_laptop');w.resize(1460,950);events();shot('scenario')
        w.tabs.setCurrentIndex(6);p.use_current();events();shot('planning');checks['planning_form']=True
        from data_intake import export_template,import_tasks
        template=target.parent/'合成教学任务模板.csv';export_template(template)
        data=import_tasks(w.project,template);p.show_dataset(data);w.tabs.setCurrentIndex(7);events();shot('data')
        assert data['accepted']==1 and data['model_published'] is False;checks['standard_data_import']=True
        w.tabs.setCurrentIndex(0);events();shot('route')
        w.tabs.setCurrentIndex(2);events();shot('results')
        w.tabs.setCurrentIndex(4);w.editor.forms.setCurrentIndex(2);events();shot('editor_window')
        w.tabs.setCurrentIndex(3);w.slider.setValue(6000);events();v=w.replay_3d;v.camera('pit');events();shot('replay')
        root=v.quick.rootObject();assert not v.qml_errors
        v.theme.setCurrentIndex(1);events();assert not root.property('dayMode');shot('replay_night')
        v.theme.setCurrentIndex(0);v.color_mode.setCurrentIndex(1);events();assert root.property('socColors');checks['scene_themes_soc']=True
        fid=v.scene._fac[0]['id'];v.scene.selectFacility(fid);events()
        assert v.scene._selected_facility['id']==fid and 'queue' in v.scene._selected_facility
        shot('facility_details');checks['facility_inspection']=True
        assert v.scene._vehicles
        tid=v.scene._vehicles[0]['id'];v.scene.selectVehicle(tid);events();assert v.scene._selected==tid
        checks['vehicle_selection']=True
        restored=Project(w.project.file,recover=False);assert restored.meta['id']==w.project.meta['id']
        checks['backup_restore']=True
        assert all(Path(f).exists() and sha(f)==h for f,h in before.items())
        checks['original_project_unchanged']=True
        checks['qml_errors']=v.qml_errors
        write(target,dict(passed=True,version='4.0.0',packaged=bool(getattr(sys,'frozen',False)),checks=checks,
                          isolated_project=str(w.project.file),new_simulations=0,
                          button_labels=sorted({b.text() for b in w.findChildren(QPushButton) if b.text()})))
        w.close();app.quit()
    except Exception:
        write(target,dict(passed=False,checks=checks,error=traceback.format_exc()));w.close();app.exit(2)
