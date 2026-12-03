"""Record the complete resource-matrix workflow using the existing native UI."""
import asyncio
from pathlib import Path
from shutil import copy2
import tempfile
from time import monotonic

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QToolTip

from core import sha, write
from locations import APP_VERSION, SOFTWARE_HOME
from record_walkthrough import BODY, FPS, WIDTH, Recorder
from record_workbench_rerun import mux, stage_project, synthesize, write_transcript
from rerun_catalog import ARCHIVE, MAIN_PROJECT
from ui import MainWindow


CHAPTERS = [
    ('01  打开资源方案对比矩阵', '运营总览 → 资源方案测算 → 归档对比矩阵',
     '打开矿山运营决策工作台，左侧是当前项目及各个功能。选择资源方案测算，再点归档对比矩阵。矩阵首页会定位到本轮重跑，原有研究对比也能从数据来源切换。接下来按实际操作顺序，先确认任务目标，再逐班检查费用，最后到地图回看执行过程。'),
    ('02  确认数据来源和默认目标', '总运量 174,000 吨 · 采煤 78,300 吨 · 剥离 95,700 吨',
     '顶部第一项是工作台重跑。右侧可以在百车、资源扩容、设施停运、道路配对和工程样例之间切换。矩阵下方显示本轮的默认目标，总运量十七万四千吨，采煤七万八千三百吨，剥离九万五千七百吨。通常先确认工况和班次，再比较相同口径的数据。这里显示的费用来自本轮汇总采用的示例费率。'),
    ('03  对照四种百车配置', '两档换电容量 × 固定与移动铲位',
     '默认打开百车铲位与换电组。第一列依次列出车辆、电铲、站点和每站电池数量。沿横向可以对比固定铲位和移动铲位，沿纵向可以对比每站五块与六块。每格把班均运量、单位费用、达标和审计放在一起。这里两种铲位设置的车辆和电铲数量都相同，比较时可以单独观察换电容量变化。'),
    ('04  分别筛选达标和审计', '勾选仅三项达标，再勾选仅审计全通过',
     '先勾选仅三项达标。移动铲位的两组达到总运量与剥离目标，采煤量低于目标，因此筛选后留下固定铲位的两组。再勾选仅审计全通过，要求这个方案里的班次都通过审计。上方的最低费用提示在同组达标方案中比较单位费用。百车组里，每站五块的固定铲位方案单位费用为一点五四四九。'),
    ('05  临时修改比较目标', '调整后的目标在当前矩阵内生效',
     '如果计划员想看一个更高或更低的目标，可以点调整比较目标。对话框分别填写总运量、采煤量和剥离量。这里把采煤临时提高到八万吨，可以看到当前筛选变为空。再恢复到七万八千三百吨，两个达标方案重新出现。整个操作只是重新筛选已完成的班次，不会提交新的运行。'),
    ('06  检查逐班费用构成', '点方案看总费用与单位费用 · 悬停查看分项',
     '点选一个方案格，下方显示对应的逐班记录。每行包含种子、总运量、采煤、剥离、班次总费用、单位费用和审计结果。把光标停在总费用上，可以看电费、设备费、周转费、换电服务费和维护费的分项。多班方案的单位费用用各班总费用之和除以总运量之和。各个目标的通过次数也能在方案标题里查看。'),
    ('07  从矩阵打开三维回放', '选择逐班记录 → 打开本次回放',
     '取消仅三项达标，就能重新看到移动铲位。选择移动铲位每站五块，再选择下面的班次，点击打开本次回放。应用直接打开该班次的原始执行记录，当前项目仍保留在左侧。回放区会标出方法、种子和已保存审计结果。可以拖动时间轴，也可以用播放按钮和倍率控制速度。'),
    ('08  查看电铲移位和换电过程', '定位设备 → 跳转时间 → 切换换电场视角',
     '先把时间轴定位到一次电铲移位。从设备视角可以看到电铲沿工作面路径移动。再跳到移位结束以后，查看它的新位置。切换到开放式换电场，能看到五座站点的布局。最后定位到一次真实换电作业，车辆进站、资源占用和返场仍来自同一班次的执行记录。选中返回项目回放，可以回到当前项目。'),
    ('09  比较资源扩容和费用', '选择煤剥混合 · 用费用着色识别同组低值',
     '再次打开矩阵，选择资源扩容，工况设为煤剥混合。各行是不同资源组合，各列是调度策略。按单位费用着色时，先确认达标和审计，再选中有代表性的方案。三百五十辆车、二十台电铲、十座站、每站十块电池的基础策略，二十班都达标且通过审计，在这一组里单位费用最低。'),
    ('10  展开扩容方案的二十班', '逐班检查最低费用方案，再从任一班次打开回放',
     '选中该方案，下方不是一个均值，而是二十条逐班记录。点选不同种子，会切换对应的费用和回放记录。可以先看总费用分项，再看三项产量是否都达标。即使方案已经被标出为组内最低，逐班信息仍然保留。打开其中一个班次，三维回放会按这次执行时的矿场和车队配置显示。'),
    ('11  按适用工况读取结果', '全剥离单列 · 不套用煤剥混合的推荐口径',
     '回到扩容矩阵，把工况从煤剥混合切到全剥离。班次的产量、费用和审计仍然可以正常查看。顶部提示说明，这三个新目标用于煤剥混合的二十一小时班次。全剥离算例保留各项数值对照，比较时尤其要看剥离量、单位费用和审计。资源组合及其回放仍按所选行定位。'),
    ('12  核对道路和到铲预测分组', '普通道路配对、窄路配对和五班验证各自查看',
     '从分组菜单可以分别进入普通道路、窄路和到铲预测验证。这里选择到铲预测验证，两列方法各有五个对应种子。先比较同种子的产量和费用，再打开某一班的回放核对车流。窄路压力测试也在独立分组里，按自己的场景和种子查看，避免把不同道路规则合成一个平均值。'),
    ('13  回看停运与恢复', '设施停运组 → 选择班次 → 跳到停运时段',
     '选择设施停运组，能看到受料点和换电站停运条件下的各个策略。先在方案格检查班次费用和审计，再打开原始日志。把时间拖到一百五十分钟，地图会标出正在停运的受料点和剩余时间。再跳到三百五十分钟，可以看换电站的停运标记。越过恢复时刻以后，标记会随时间轴消失。'),
    ('14  复核半幅通行与封路', '项目交通算例 → 故障班次 → 二维与三维',
     '在项目交通算例里选百车故障班次。半幅通行和封路可以先在二维地图看受影响的路段。切到三维，再查看受料点和换电站。回放只读取这个案例原来的事件，因此可以将不同时间点的道路状态和车队行为对上。短班次的费用和产量同样可查，并在矩阵里与二十一小时班次分开。'),
    ('15  从结果回到方案选择', '确认工况 → 检查逐班目标与审计 → 核对费用与回放',
     '实际选方案时，可以按这个顺序操作。先选正确的工况与分组，再检查三个目标和审计。确定有达标候选后，比较单位费用，并打开几个有代表性的班次复核。需要查历史对照，可以从数据来源切换回旧归档。参数与筛选只影响当前矩阵的显示，论文冻结归档仍用它原来的结果和校验值。'),
]


def capture(rec, audio):
    w=rec.window
    matrix=None
    errors=[]
    w.error=lambda error:errors.append(str(error))
    w.open_project(rec.folder/'项目副本'/'project.json')

    def chapter(index, actions):
        title,hint,_=CHAPTERS[index]
        rec.caption(title,hint)
        seconds=audio[index][1]+2.4
        start=rec.frames
        for at,action in actions:
            left=start+round(seconds*at*FPS)-rec.frames
            if left>0:rec.hold(left/FPS)
            action()
            if errors:raise RuntimeError(str(errors))
        left=start+round(seconds*FPS)-rec.frames
        if left>0:rec.hold(left/FPS)

    def open_matrix():
        nonlocal matrix
        rec.tab(6)
        rec.click(w.product.matrix_button)
        matrix=w.product.resource_matrix
        assert matrix.source.currentData()=='rerun'

    def pick(predicate):
        key=next(k for k,value in matrix.grid.items() if predicate(value))
        box=matrix.matrix
        item=box.item(*key)
        box.scrollToItem(item)
        point=box.visualItemRect(item).center()
        rec.pointer=(w.mapFromGlobal(box.viewport().mapToGlobal(point)),monotonic()+1.8)
        QTest.mouseClick(box.viewport(),Qt.MouseButton.LeftButton,pos=point)
        QTest.qWait(200)

    def fee_tip(row=0):
        matrix.seeds.setCurrentCell(row,4)
        item=matrix.seeds.item(row,4)
        pos=matrix.seeds.viewport().mapToGlobal(matrix.seeds.visualItemRect(item).center())
        QToolTip.showText(pos,item.toolTip(),matrix.seeds)

    def change_coal(value, hold=3.5):
        def fill(dialog):
            control=dialog.findChildren(QDoubleSpinBox)[1]
            rec.field(control,value)
        rec.modal(lambda:rec.click(matrix.goal_button),QDialog,fill,lambda dialog:dialog.accept(),delay=hold)

    def play_open():
        QToolTip.hideText()
        rec.click(matrix.replay_buttons[0])
        assert w.rerun_replay

    fixed=lambda r:r['label']=='固定铲位' and r['configuration'][-1]==5
    moving=lambda r:r['label']=='移动铲位' and r['configuration'][-1]==5
    large=lambda r:r['label']=='Basic' and r['configuration']==(350,20,10,10)
    chapter(0,[(.35,lambda:rec.tab(6)),(.65,open_matrix)])
    chapter(1,[(.16,lambda:rec.reveal(matrix.source)),(.43,lambda:rec.reveal(matrix.rerun_group)),
               (.73,lambda:rec.reveal(matrix.goal_text))])
    chapter(2,[(.15,lambda:pick(fixed)),(.5,lambda:pick(moving)),(.76,lambda:pick(fixed))])
    chapter(3,[(.15,lambda:rec.click(matrix.goals_only)),(.46,lambda:rec.click(matrix.audit_only))])
    chapter(4,[(.18,lambda:change_coal(80000)),(.62,lambda:change_coal(78300))])
    chapter(5,[(.20,lambda:pick(fixed)),(.52,fee_tip),(.9,QToolTip.hideText)])
    chapter(6,[(.14,lambda:rec.click(matrix.goals_only)),(.26,lambda:pick(moving)),(.52,play_open)])

    def shovel(moved=False):
        schedule=w.replay['scenario']['shovel_motion']
        fid=max(schedule,key=lambda key:sum(m['distance_m'] for m in schedule[key]['moves']))
        event=schedule[fid]['moves'][-1]
        t=event['end_min']+.5 if moved else event['start_min']+.32*event['distance_m']/event['speed_m_min']
        w.seek_replay_time(t*60)
        w.replay_3d.locate_device('facility',fid)
        w.replay_3d.quick.rootObject().setProperty('distance',15.)
    def yard():
        t=next((a['start']+a['end'])*30 for a in w.replay['trace_segments'] if a['state']=='swapping')
        w.seek_replay_time(t)
        w.replay_3d.camera('yard')
    chapter(7,[(.1,shovel),(.36,lambda:shovel(True)),(.61,yard),(.92,lambda:rec.click(w.close_rerun_button))])

    def expansion():
        open_matrix()
        rec.combo(matrix.rerun_group,'resource')
        rec.combo(matrix.shade,'cost')
    chapter(8,[(.12,expansion),(.45,lambda:rec.click(matrix.goals_only)),
               (.58,lambda:rec.click(matrix.audit_only)),(.73,lambda:pick(large))])
    chapter(9,[(.2,lambda:fee_tip(3)),(.44,lambda:fee_tip(14)),(.6,play_open),
               (.76,lambda:w.seek_replay_time(430*60))])
    def spoil():
        rec.click(w.close_rerun_button)
        expansion()
        rec.combo(matrix.case,'spoil')
    chapter(10,[(.1,spoil),(.55,lambda:pick(lambda r:r['label']=='Basic'))])
    chapter(11,[(.13,lambda:rec.combo(matrix.rerun_group,'traffic/paired/ordinary')),
                (.27,lambda:rec.combo(matrix.rerun_group,'traffic/paired/narrow')),
                (.47,lambda:rec.combo(matrix.rerun_group,'traffic/validation/ordinary')),
                (.72,lambda:pick(lambda r:'到铲预测' in r['label']))])
    def recovery():
        rec.combo(matrix.rerun_group,'recovery/fault')
        pick(lambda r:True)
        play_open()
    def inspect_outage(minute,fid):
        w.seek_replay_time(minute*60)
        w.replay_3d.locate_device('facility',fid)
    chapter(12,[(.12,recovery),(.4,lambda:inspect_outage(150,'FAC_021')),
                (.62,lambda:inspect_outage(350,'FAC_027')),(.82,lambda:inspect_outage(375,'FAC_027'))])
    def local():
        rec.click(w.close_rerun_button)
        open_matrix()
        rec.combo(matrix.rerun_group,'local_traffic')
        pick(lambda r:r['configuration'][0].startswith('100车／480分钟 · 故障'))
        play_open()
    def incident(kind, view):
        w.replay_views.setCurrentIndex(view)
        event=next(e for e in w.traffic_replay.incidents if e['kind']==kind)
        w.seek_replay_time((event['start_s']+event['end_s'])/2)
        if not view:w.replay_3d.locate_device('facility',event['target'])
    chapter(13,[(.11,local),(.27,lambda:incident('road_partial',1)),(.44,lambda:incident('road_full',1)),
                (.61,lambda:incident('crusher_out',0)),(.78,lambda:incident('swap_out',0))])
    def wrap():
        rec.click(w.close_rerun_button)
        open_matrix()
        rec.click(matrix.goals_only)
        rec.click(matrix.audit_only)
    chapter(14,[(.1,wrap),(.43,lambda:pick(fixed)),(.67,lambda:rec.combo(matrix.source,'v12')),
                (.83,lambda:rec.combo(matrix.source,'rerun'))])
    matrix.close()


def main():
    output=SOFTWARE_HOME/'操作示例_100车'/'矿山运营决策工作台_V5.3.1_重跑矩阵完整操作_AI配音.mp4'
    with tempfile.TemporaryDirectory(prefix='rerun_walkthrough_',dir=output.parent) as tmp:
        folder=Path(tmp)
        stage_project(MAIN_PROJECT,folder/'项目副本')
        audio=asyncio.run(synthesize(CHAPTERS,folder))
        print('Narration seconds:',round(sum(p[1] for p in audio),1),flush=True)
        app=QApplication([])
        app.setApplicationVersion(APP_VERSION)
        app.setQuitOnLastWindowClosed(False)
        app.setFont(QFont('Microsoft YaHei UI',10))
        window=MainWindow()
        window.setFixedSize(WIDTH,BODY)
        window.show()
        QTest.qWait(600)
        rec=Recorder(app,window,folder)
        rec.tick.start(round(1000/FPS))
        try:
            capture(rec,audio)
        finally:
            rec.finish()
            window.close()
        path=folder/'transcript.srt'
        cues=write_transcript(path,rec.captions,audio,CHAPTERS)
        mux(rec,audio,output,folder,subtitles=path)
        copy2(path,output.with_suffix('.srt'))
        write(output.with_stem(output.stem+'_核验').with_suffix('.json'),
              dict(version=APP_VERSION,duration_s=rec.frames/FPS,subtitle_cues=cues,voice='zh-CN-YunxiNeural',
                   sha256=sha(output),source_sha256=sha(ARCHIVE/'完整重跑逐班.csv'),
                   chapters=[dict(at_s=round(start/FPS,1),title=title) for start,_,title,_ in rec.captions]))
    print(output,flush=True)


if __name__=='__main__':
    main()
