"""Windows acceptance for saved vehicle attributes and representative road curves."""
from math import isclose, isfinite
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from core import read, sha, write
from vehicle_conditions import DEFAULT, PROFILE_FILE, effective_payload, estimate
from vehicle_curve_calibration import has_curve_soc, has_curve_speed


def verify(window, app, target):
    target.parent.mkdir(parents=True,exist_ok=True)
    page=window.product.vehicle_conditions
    try:
        assert window.project.root.name.startswith('车辆工况验收_'),'验收请使用独立项目副本'
        project=window.project
        watched=[project.file,project.model_dir()/'mine.json',project.model_dir()/'query_joint_shrinkage_100.json']
        digests={p:sha(p) for p in watched}
        window.tabs.setCurrentIndex(window.product.vehicle_index)
        QTest.qWait(450)
        assert len(page.groups)==5 and page.rows.rowCount()>=5
        default=dict(page.profile())
        assert default==DEFAULT
        window.resize(1460,950)
        page.ensureWidgetVisible(page.load,20,75)
        QTest.qWait(200)

        def click_arrow(button):
            center=window.mapFromGlobal(button.mapToGlobal(button.rect().center()))
            hit=window.childAt(center)
            assert hit is button, f'箭头的点击位置被 {type(hit).__name__} 覆盖'
            QTest.mouseClick(hit,Qt.MouseButton.LeftButton)

        assert page.load.value()==50
        click_arrow(page.load_up)
        assert page.load.value()==51
        assert isclose(page.speed.marker['load_t'],87*.51)
        assert page.energy.marker==page.speed.marker
        assert any(page.rows.item(i,0).text().endswith('-L051') for i in range(page.rows.rowCount()))
        click_arrow(page.load_down)
        assert page.load.value()==50
        page.load.setValue(99)
        click_arrow(page.load_up)
        assert page.load.value()==100 and not page.load_up.isEnabled()
        click_arrow(page.load_down)
        assert page.load.value()==99 and page.load_up.isEnabled()
        page.load.setValue(1)
        click_arrow(page.load_down)
        assert page.load.value()==0 and not page.load_down.isEnabled()
        click_arrow(page.load_up)
        assert page.load.value()==1 and page.load_down.isEnabled()
        page.load.setValue(50)

        roads=[r for g in page.groups for r in g['roads']]
        coverage={r['road'] for r in roads}
        assert all(r['id'] in coverage for r in window.mine['roads'] if not r.get('blocked'))
        assert all(isfinite(estimate(road,DEFAULT,87*p/100)['kwh_km'])
                   for road in roads for p in (0,25,50,75,100))
        for group in page.groups:
            central=[r for r in group['roads'] if abs(r['grade_pct']-group['grade_pct'])<=3]
            if any(map(has_curve_soc,central)):
                assert has_curve_soc(group['roads'][0])
        speed_coverage=sum(map(has_curve_speed,roads))
        soc_coverage=sum(map(has_curve_soc,roads))
        grade_coverage=sum(r['gps_grade_used'] for r in roads)
        partial_coverage=sum(bool(r['grade_overlap']) for r in roads)
        if soc_coverage:
            pair=next(((i,j,road) for i,group in enumerate(page.groups) for j,road in enumerate(group['roads'])
                       if road['way']=='ab' and all(c['speed'] and c['soc'] for c in road['curve_observed'].values())
                       and any(r['road']==road['road'] and r['way']=='ba' and has_curve_speed(r) for r in roads)),None)
            assert pair is not None
            i,j,road=pair
            page.cluster.setCurrentIndex(i)
            page.road.setCurrentIndex(j)
            assert page.speed.points and page.energy.points
            assert [p[0] for p in page.energy.points]==['empty','loaded']
            assert '参考容量换算' in page.legend.text()
            ba=next((i,j) for i,g in enumerate(page.groups) for j,r in enumerate(g['roads'])
                    if r['road']==road['road'] and r['way']=='ba')
            page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
            assert window.grab().save(str(target.parent/'04_实车观测与曲线.png'))
            page.cluster.setCurrentIndex(ba[0])
            page.road.setCurrentIndex(ba[1])
            assert page.chosen_road()['way']=='ba' and 'BA 方向' in page.observation.text()
            assert page.speed.points
            assert window.grab().save(str(target.parent/'05_反向实车观测.png'))
            page.ensureWidgetVisible(page.load,20,75)

        references={r['key']:r for r in roads}
        assert len(references)==len(roads)
        if len(roads)==546 and 'S00179@213 / AB' in references:
            steep=[r for r in roads if r['grade_pct']<=-6]
            assert len(steep)==81 and all(r in page.groups[0]['roads'] for r in steep)
            assert all(abs(r['grade_pct'])>2 for r in page.groups[0]['roads'])
            capped=references['S00179@213 / AB']
            assert isclose(capped['speed_kmh'][0],45.)
            assert capped['group_speed'][0]['source']=='observed'
            assert isclose(capped['group_speed'][0]['kmh'],9.64,abs_tol=.05)
            fast=next(g for g in page.groups if g['code']=='G03')
            assert all(abs(r['grade_pct'])<=2 and has_curve_speed(r) for r in fast['roads'])
            corrected=references['S00208@240 / AB']
            assert corrected in fast['roads']
            assert isclose(estimate(corrected,DEFAULT,0.)['speed_kmh'],30.02,abs_tol=.1)
            cases=(('S00208@240 / AB','13_S00208空载车速校准.png'),
                   ('S00172@194 / BA','14_S00172净电量复核.png'))
            for key,screenshot in cases:
                group_index,road_index=next((i,j) for i,g in enumerate(page.groups)
                                            for j,r in enumerate(g['roads']) if r['key']==key)
                page.cluster.setCurrentIndex(group_index)
                page.road.setCurrentIndex(road_index)
                assert page.speed.points and page.energy.points
                page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
                QTest.qWait(250)
                assert window.grab().save(str(target.parent/screenshot))
            for group_index,screenshot in ((0,'11_陡下坡工况.png'),(1,'12_近水平工况.png')):
                page.cluster.setCurrentIndex(group_index)
                page.road.setCurrentIndex(0)
                assert '分组参考车速中位数' in page.cluster.toolTip()
                assert '同路同向实车' in page.observation.toolTip()
                page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
                QTest.qWait(200)
                assert window.grab().save(str(target.parent/screenshot))
        if partial_coverage:
            paired=references['S00193@142 / AB']
            reversed_=references['S00193@142 / BA']
            lo,hi=paired['grade_overlap']['interval_m']
            assert paired['gps_grade_used'] and reversed_['gps_grade_used']
            assert isclose(paired['grade_pct'],-reversed_['grade_pct'],abs_tol=1e-6)
            assert isclose(sum(length for length,_ in paired['profile']),paired['length_m'])
            assert isclose(sum(length for length,g in paired['profile'] if g==paired['gps_grade_pct']),hi-lo)
            assert hi-lo<paired['length_m']
            i,j=next((i,j) for i,g in enumerate(page.groups) for j,r in enumerate(g['roads']) if r is paired)
            page.cluster.setCurrentIndex(i)
            page.road.setCurrentIndex(j)
            assert '局部 GPS' in page.road_note.text() and '12–56 m' in page.road_note.toolTip()
            page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
            QTest.qWait(100)
            assert window.grab().save(str(target.parent/'08_局部同区间校正.png'))
            page.ensureWidgetVisible(page.load,20,75)
        if grade_coverage and {'S00183@141 / AB','S00183@141 / BA','S00179@213 / AB'}<=references.keys():
            corrected=references['S00183@141 / AB']
            reverse=references['S00183@141 / BA']
            short=references['S00179@213 / AB']
            assert corrected['gps_grade_used'] and reverse['gps_grade_used']
            assert corrected['map_grade_pct']>6 and abs(corrected['grade_pct'])<1
            assert isclose(corrected['grade_pct'],-reverse['grade_pct'])
            assert not short['gps_grade_used'] and short['gps_grade_pct'] is not None
            assert estimate(short,DEFAULT,0.)['speed_kmh']<16
            for road,filename in ((corrected,'06_GPS高程校核.png'),(short,'07_模拟坡度与历史低速.png')):
                index,member=next((i,j) for i,g in enumerate(page.groups) for j,r in enumerate(g['roads'])
                                  if r is road)
                page.cluster.setCurrentIndex(index)
                page.road.setCurrentIndex(member)
                assert ('GPS 同区间估计' if road['gps_grade_used'] else 'GPS 候选') in page.road_note.text()
                assert '25%–75%' in page.road_note.toolTip()
                page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
                QTest.qWait(100)
                assert window.grab().save(str(target.parent/filename))
            page.ensureWidgetVisible(page.load,20,75)

        example=next(((i,j) for i,group in enumerate(page.groups) for j,road in enumerate(group['roads'])
                      if road['key']=='MR007@254 / BA'),None)
        if example is not None:
            page.cluster.setCurrentIndex(example[0])
            page.road.setCurrentIndex(example[1])
            assert '模拟高程' in page.road_note.text()
            assert '按相近历史工况估算' in page.observation.text()
            assert '外推路段' in page.measured.text()
            assert not page.speed.points and not page.energy.points
            click_arrow(page.load_up)
            assert page.load.value()==51 and isclose(page.energy.marker['load_t'],44.37)
            QTest.qWait(200)
            assert window.grab().save(str(target.parent/'03_载重上箭头与数据来源.png'))
            page.load.setValue(50)
        page.cluster.setCurrentIndex(0)
        slopes=[group['grade_pct'] for group in page.groups]
        assert min(slopes)<0<max(slopes) and sorted(slopes)==slopes
        light=page.chosen_road()
        page.cluster.setCurrentIndex(len(page.groups)-1)
        uphill=page.chosen_road()
        assert light['key']!=uphill['key'] and uphill['grade_pct']>light['grade_pct']
        assert page.map.route_item is not None
        assert page.speed.rows[-1]['load_t']==87
        assert isclose(effective_payload(default,'coal'),49.5,abs_tol=1e-9)
        nominal=estimate(uphill,default,60)
        page.inputs['curb_t'].setValue(72)
        page.inputs['payload_t'].setValue(80)
        changed=estimate(uphill,page.profile(),60)
        assert changed['energy_kwh']>nominal['energy_kwh']
        page.load.setValue(75)
        assert page.speed.marker['load_t']==60 and page.energy.marker==page.speed.marker
        page.save()
        assert read(project.path(PROFILE_FILE))['profile']==page.profile()
        page.set_profile(DEFAULT)
        page.identity=None
        page.refresh_project()
        assert page.profile()['curb_t']==72 and page.profile()['payload_t']==80
        page.cluster.setCurrentIndex(len(page.groups)-1)
        page.load.setValue(75)
        QTest.qWait(450)
        assert window.grab().save(str(target.parent/'02_上坡与自定载重.png'))
        page.set_profile(DEFAULT)
        page.cluster.setCurrentIndex(0)
        page.material.setCurrentIndex(page.material.findData('coal'))
        page.load.setValue(100)
        QTest.qWait(300)
        assert isclose(page.energy.marker['load_t'],49.5,abs_tol=1e-9)
        assert window.grab().save(str(target.parent/'01_道路分型与煤炭载重.png'))
        traces=page.trace_overlay
        assert page.review_road.count()==9 and len(traces.entries)==8
        for key in traces.entries:
            page.review_road.setCurrentIndex(page.review_road.findData(key))
            assert page.chosen_road()['road']==key and page.speed.rows and page.energy.rows
            assert traces.items and traces.drawn_directions
        page.review_road.setCurrentIndex(page.review_road.findData('S00179@213'))
        assert traces.drawn_directions==('ab','ba')
        assert '共同区间' in page.trace_note.text() and '实际校正范围' not in page.trace_note.text()
        assert traces.entries['S00179@213']['comparison']['interval_m']==[18,56]
        assert traces.entries['S00179@213']['audit']['approved_local'] is None
        page.material.setCurrentIndex(0)
        page.load.setValue(50)
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
        QTest.qWait(220)
        assert window.grab().save(str(target.parent/'09_第二条路轨迹与工况曲线.png'))
        speed_before=page.speed.marker
        page.gps_layer.setCurrentIndex(page.gps_layer.findData('ba'))
        assert traces.drawn_directions==('ba',) and page.speed.marker==speed_before
        page.gps_layer.setCurrentIndex(page.gps_layer.findData('off'))
        assert not traces.items and page.energy.rows
        page.gps_layer.setCurrentIndex(page.gps_layer.findData('both'))
        page.review_road.setCurrentIndex(page.review_road.findData('S00194@143'))
        assert '实际校正范围' in page.trace_note.text()
        QTest.qWait(200)
        assert window.grab().save(str(target.parent/'10_局部校正与工况曲线.png'))
        page.review_road.setCurrentIndex(page.review_road.findData('S00043@57'))
        assert traces.drawn_directions==('ba',) and '仅有单向' in page.trace_note.text()
        assert all(sha(p)==digest for p,digest in digests.items())
        saved=dict(passed=True,version=app.applicationVersion(),roads=sum(len(c['roads']) for c in page.groups),
                   physical_roads=len(coverage),speed_coverage=speed_coverage,soc_coverage=soc_coverage,
                   grade_coverage=grade_coverage,partial_grade_coverage=partial_coverage,
                   cluster_mean_grades=slopes,representatives={c['code']:c['roads'][0]['key'] for c in page.groups},
                   custom_vehicle=read(project.path(PROFILE_FILE))['profile'],
                   example=changed,mouse_clicks_verified=True,review_roads=len(traces.entries),
                   grade_trace_fragments=sum(len(r['traces']) for r in traces.entries.values()),
                   calculations_started=False)
    except Exception:
        saved=dict(passed=False,error=traceback.format_exc())
    write(target,saved)
    window.close()
    app.exit(0 if saved['passed'] else 1)
