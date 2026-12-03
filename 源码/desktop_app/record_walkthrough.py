"""Record an example workflow in the desktop app using a separate project."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLineEdit,
                               QMessageBox, QPushButton, QScrollArea, QToolBar)

from core import read, sha, write
from locations import APP_VERSION, PROJECTS_HOME, SOFTWARE_HOME
from mine_editor import point_at
from ui import MainWindow, NewProjectDialog

FPS = 12
WIDTH, BODY, HEIGHT = 1460, 950, 1080
TRUCKS = 100
SHIFT_MINUTES = 480
FEES = dict(energy_price_per_kwh=.45, vehicle_fee_per_hour=120, shovel_fee_per_hour=420,
            station_fee_per_hour=70, turnover_slot_fee_per_hour=12,
            swap_service_fee_per_event=25, maintenance_fee_per_km=1.2)
TARGETS = dict(total_tons=60000, coal_tons=25000, spoil_tons=35000)
TYRE = dict(price=9000, life=5000, power=2, grade_weight=.25)
FFMPEG = Path(os.environ.get('BOONRAY_FFMPEG', 'ffmpeg'))


class Recorder:
    def __init__(self, app, window, folder):
        self.app, self.window, self.folder = app, window, folder
        self.frames = 0
        self.captions = []
        self.active = None
        self.pointer = None
        self.error = None
        self.spots = []
        self.job_results = []
        self.log = (folder / '编码日志.txt').open('wb')
        self.raw = folder / '矿山运营决策工作台_功能演示.partial.mp4'
        self.encoder = subprocess.Popen(
            [str(FFMPEG), '-hide_banner', '-loglevel', 'warning', '-y', '-f', 'rawvideo',
             '-pixel_format', 'bgra', '-video_size', f'{WIDTH}x{HEIGHT}', '-framerate', str(FPS),
             '-i', '-', '-c:v', 'libx264', '-threads', '4', '-preset', 'veryfast', '-crf', '19',
             '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(self.raw)],
            stdin=subprocess.PIPE, stdout=self.log, stderr=self.log, creationflags=subprocess.CREATE_NO_WINDOW)
        self.tick = QTimer()
        self.tick.setTimerType(Qt.TimerType.PreciseTimer)
        self.tick.timeout.connect(self.capture)

    def caption(self, title, body):
        self.finish_caption()
        self.active = self.frames, title, body
        print(f'{self.frames/FPS:06.1f} {title} {body}', flush=True)

    def finish_caption(self):
        if self.active is not None and self.frames > self.active[0]:
            start, title, body = self.active
            self.captions.append((start, self.frames, title, body))
        self.active = None

    def capture(self):
        if self.active is None:
            return
        try:
            img = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
            img.fill(QColor('#162a3d'))
            painter = QPainter(img)
            try:
                window = self.window
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.drawPixmap(QRect(0, 0, WIDTH, BODY), window.grab())
                for dialog in self.app.topLevelWidgets():
                    if isinstance(dialog, QDialog) and dialog.isVisible() and dialog.parentWidget() is not None:
                        offset = window.mapFromGlobal(dialog.mapToGlobal(QPoint(0, 0)))
                        box = QRect(offset.x(), offset.y(), dialog.width(), dialog.height())
                        painter.fillRect(QRect(box.x()-2, box.y()-24, box.width()+4, box.height()+28),
                                         QColor('#285571'))
                        painter.setPen(QColor('#ffffff'))
                        painter.setFont(QFont('Microsoft YaHei UI', 11))
                        painter.drawText(QRect(box.x()+8, box.y()-24, box.width()-14, 24),
                                         Qt.AlignmentFlag.AlignVCenter, dialog.windowTitle())
                        painter.drawPixmap(box, dialog.grab())
                if self.pointer and time.monotonic() <= self.pointer[1]:
                    point = self.pointer[0]
                    painter.setPen(QPen(QColor('#f25836'), 3))
                    painter.setBrush(QColor(255, 224, 138, 80))
                    painter.drawEllipse(point, 13, 13)
                _, title, body = self.active
                painter.fillRect(QRect(0, BODY, WIDTH, 4), QColor('#49b8bc'))
                painter.setPen(QColor('#8fe2df'))
                painter.setFont(QFont('Microsoft YaHei UI', 16, QFont.Weight.DemiBold))
                painter.drawText(QRect(38, BODY+14, WIDTH-76, 26), Qt.AlignmentFlag.AlignVCenter, title)
                painter.setPen(QColor('#ffffff'))
                painter.setFont(QFont('Microsoft YaHei UI', 22))
                painter.drawText(QRect(38, BODY+45, WIDTH-76, 76),
                                 Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, body)
            finally:
                painter.end()
            self.encoder.stdin.write(img.constBits())
            self.frames += 1
        except Exception as e:
            self.error = e
            self.tick.stop()

    def hold(self, seconds=2.8):
        target = self.frames + round(seconds*FPS)
        deadline = time.monotonic() + max(10, seconds*3)
        while self.frames < target and not self.error and time.monotonic() < deadline:
            QTest.qWait(30)
        if self.error:
            raise self.error
        if self.frames < target:
            raise TimeoutError('录屏帧率或窗口状态异常')

    def step(self, title, body, seconds=3.4):
        self.caption(title, body)
        self.hold(seconds)

    def reveal(self, widget):
        parent = widget.parentWidget()
        while parent:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(widget, 12, 20)
            parent = parent.parentWidget()
        QTest.qWait(110)
        self.pointer = (self.window.mapFromGlobal(widget.mapToGlobal(widget.rect().center())),
                        time.monotonic()+1.7)

    def click(self, widget):
        self.reveal(widget)
        if not widget.isEnabled():
            raise RuntimeError(f'按钮不可用：{getattr(widget, "text", lambda:"")()}')
        if isinstance(widget,QCheckBox):
            position=QPoint(8,widget.height()//2)
            self.pointer=(self.window.mapFromGlobal(widget.mapToGlobal(position)),time.monotonic()+1.7)
            QTest.mouseClick(widget,Qt.MouseButton.LeftButton,pos=position)
        else:
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
        QTest.qWait(140)

    def button(self, label, within=None):
        scope = within or self.window
        hits = [b for b in scope.findChildren(QPushButton) if b.text() == label and b.isVisible()]
        if len(hits) != 1:
            raise RuntimeError(f'可见按钮 {label} 的匹配数量为 {len(hits)}')
        return hits[0]

    def press(self, label, within=None):
        self.click(self.button(label, within))

    def combo(self, widget, key):
        at = widget.findData(key)
        if at < 0:
            raise ValueError(f'下拉列表没有 {key}')
        self.reveal(widget)
        widget.setCurrentIndex(at)
        QTest.qWait(220)

    def field(self, w, value):
        self.reveal(w)
        if hasattr(w, 'setText'):
            w.setText(str(value))
        elif hasattr(w, 'setPlainText'):
            w.setPlainText(str(value))
        else:
            w.setValue(value)
        QTest.qWait(250)

    def tab(self, index):
        self.window.tabs.setCurrentIndex(index)
        self.window.tree.setFocus()
        QTest.qWait(400)

    def toolbutton(self, key):
        action = self.window.actions[key]
        for toolbar in self.window.findChildren(QToolBar):
            button = toolbar.widgetForAction(action)
            if button and button.isVisible():
                return button
        raise ValueError('找不到工具栏入口 '+key)

    def modal(self, action, cls, fill, accept, delay=1.7):
        monitor = QTimer()
        result = []
        def ready():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, cls):
                monitor.stop()
                try:
                    fill(dialog)
                    self.hold(delay)
                    accept(dialog)
                    result.append(True)
                except Exception as e:
                    result.append(e)
                    dialog.reject()
        monitor.timeout.connect(ready)
        monitor.start(110)
        action()
        monitor.stop()
        if not result or result[0] is not True:
            raise RuntimeError(f'对话框未完成 {cls.__name__}：{result}')

    def file_dialog(self, action, path):
        def fill(d):
            d.setDirectory(str(path.parent))
            QTest.qWait(250)
            field=d.findChild(QLineEdit,'fileNameEdit')
            if field is None:
                raise RuntimeError('文件对话框缺少文件名输入框')
            field.setText(path.name)
            self.reveal(field)
        self.modal(action, QFileDialog, fill, lambda d: d.accept(), delay=2.0)

    def worker(self, seconds=900):
        w = self.window
        path = w.job_path
        limit = time.monotonic()+seconds
        stopped_at = self.frames + FPS*5
        paused = False
        while w.process is not None and not self.error and time.monotonic() < limit:
            if self.frames >= stopped_at and not paused:
                self.tick.stop()
                paused = True
            QTest.qWait(55)
        if paused:
            self.tick.start(round(1000/FPS))
        if self.error:
            raise self.error
        if w.process is not None:
            raise TimeoutError('后台操作未在规定时间内完成')
        data = read(path)
        if data['state'] != 'succeeded':
            raise ValueError(data.get('message', data['state']))
        self.job_results.append(data['kind'])
        return read(w.project.root / data['output'])

    def finish(self):
        self.tick.stop()
        self.finish_caption()
        self.encoder.stdin.close()
        if self.encoder.wait(timeout=60) != 0:
            raise RuntimeError('视频编码失败')
        self.log.close()

    def write_subtitles(self,path):
        def stamp(frame):
            millis = round(frame/FPS*1000)
            seconds, ms = divmod(millis,1000)
            hours, rest = divmod(seconds,3600)
            minutes, seconds = divmod(rest,60)
            return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'
        subtitles = '\n\n'.join(
            f'{i}\n{stamp(start)} --> {stamp(end)}\n{title}\n{body}'
            for i,(start,end,title,body) in enumerate(self.captions,1))+'\n'
        path.with_suffix('.srt').write_text(subtitles,encoding='utf-8-sig')

    def deliver(self):
        path = self.folder / '矿山运营决策工作台_功能演示.mp4'
        self.raw.replace(path)
        self.write_subtitles(path)
        return path


def walk(r):
    w = r.window
    out = r.folder
    name = '煤剥混合_100车示例_'+time.strftime('%Y%m%d_%H%M%S')
    r.tick.start(round(1000/FPS))
    r.step('01  新建独立示例项目','在 V5.2.2 新建煤剥混合示例，依次展示地图编辑、100 车运营和费用测算。',4.1)
    r.caption('01  新建独立项目','单击「新建项目」，填写项目名和 D 盘保存目录，模板选择「煤剥混合」。')
    def setup(d):
        d.name.setText(name)
        d.folder.setText(str(PROJECTS_HOME))
        d.case.setCurrentIndex(d.case.findData('mixed'))
    r.modal(lambda:r.click(r.toolbutton('new')),NewProjectDialog,setup,
            lambda d:r.click(d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)),3.6)
    p = w.project
    project_file = p.file
    assert p.meta['case']=='mixed' and project_file.is_file()
    model0 = p.current_revision
    r.step('01  新建独立项目','项目从模板复制地图、工况查询参数和策略配置。模型版本、运行结果与报表都保存在项目目录。',4.0)

    r.tab(w.product.data_index)
    task_csv = p.root / 'reports/合成任务示例.csv'
    r.caption('02  导入历史任务 CSV','先「下载CSV模板」。按列填车辆、起终点、带时区的时间、距离和 SOC。本节用一条合成示例核验格式。')
    r.file_dialog(lambda:r.press('下载CSV模板'),task_csv)
    assert task_csv.is_file()
    guidance=task_csv.with_suffix('.说明.txt')
    guidance.write_text(guidance.read_text(encoding='utf8').replace('教学','示例'),encoding='utf8')
    r.hold(2.0)
    r.caption('02  导入历史任务 CSV','选择「导入任务CSV」，查看有效任务、排除理由和路线分组。导入用于质量检查与统计。')
    r.file_dialog(lambda:r.press('导入任务CSV'),task_csv)
    assert r.worker()['accepted']==1
    r.hold(3.7)

    r.tab(4)
    ed = w.editor
    r.press('从当前版本新建草稿',ed)
    ed.forms.setCurrentIndex(2)
    r.step('03  地图草稿与设施类型','所有改动先落在草稿。采煤装载点选「采煤电铲」，原煤受料／卸载点是另一类设施。')
    loader=next(f for f in ed.source['facilities'] if f['type']=='coal_shovel')
    donor=ed.find('roads',loader['access_road_id'])
    end_node=donor['to']
    x,y=ed.find('nodes',end_node)['xy']
    road_id,node_id,coal_id='EXAMPLE_ROAD_01','EXAMPLE_NODE_01','EXAMPLE_COAL_01'
    ed.forms.setCurrentIndex(0)
    r.caption('04  新增节点和示例支路','在「节点连接」录入节点 ID 和米制坐标。路面线条相交时，连接仍由节点 ID 决定。')
    for widget,value in ((ed.node_id,node_id),(ed.node_x,x+32),(ed.node_y,y+38)):
        r.field(widget,value)
    r.press('新增节点',ed)
    assert ed.find('nodes',node_id)
    r.hold(2.0)
    ed.forms.setCurrentIndex(1)
    r.combo(ed.roads,donor['id'])
    r.caption('04  新增节点和示例支路','为新支路填独立道路 ID，选已有起点和新节点作为终点。设置双向，并指定一条参照道路。')
    for widget,value in ((ed.road_id,road_id),(ed.points,'[]'),(ed.z_start,''),(ed.z_end,'')):
        r.field(widget,value)
    for widget,value in ((ed.road_from,end_node),(ed.road_to,node_id),(ed.direction,'both'),
                         (ed.donor,donor['id']),(ed.traffic_mode,'ordinary')):
        r.combo(widget,value)
    r.press('新增道路',ed)
    assert ed.find('roads',road_id)
    r.hold(2.0)
    r.caption('05  配置道路通行属性','选择新支路，在通行属性设置有效宽度、会车限速和受限区间，按「应用通行属性」写入草稿。')
    r.combo(ed.roads,road_id)
    r.combo(ed.traffic_mode,'passing')
    for widget,value in ((ed.traffic_width,'18'),(ed.passing_speed,12),(ed.traffic_start,20),(ed.traffic_end,80)):
        r.field(widget,value)
    r.press('应用通行属性',ed)
    assert ed.find('roads',road_id)['traffic']['mode']=='passing'
    r.hold(2.8)

    ed.forms.setCurrentIndex(2)
    r.caption('06  新建采煤装载点','为设施填唯一 ID 和名称，类型选「采煤电铲」。选择刚建好的支路作为接入道路。')
    r.combo(ed.facilities,loader['id'])
    r.field(ed.fac_id,coal_id)
    r.field(ed.fac_label,'示例采煤点 01')
    r.combo(ed.fac_kind,'coal_shovel')
    r.hold(2.8)
    r.caption('06  新建采煤装载点','接入比例 0 在道路起点，1 在终点。本例填 0.80，点击「位置对齐接入点」，再点「新增设施」。')
    r.combo(ed.fac_access,road_id)
    r.field(ed.fac_fraction,.80)
    r.press('位置对齐接入点',ed)
    r.press('新增设施',ed)
    assert ed.find('facilities',coal_id)['access_road_id']==road_id
    r.combo(ed.facilities,coal_id)
    r.hold(3.0)

    spoil=next(f for f in reversed(ed.source['facilities']) if f['type']=='overburden_shovel')
    spoil_id=spoil['id']
    r.caption('07  删除一个采土装载点','选择一台剥离电铲，并核对设施 ID。它是采土装载点，排土点承担卸载。')
    r.combo(ed.facilities,spoil_id)
    r.hold(2.8)
    r.caption('07  删除一个采土装载点','点击「删除设施」。如选错，可点上方「撤销」核对，确认后再点「重做」。')
    r.press('删除设施',ed)
    assert ed.find('facilities',spoil_id) is None
    r.hold(1.4)
    r.press('撤销',ed)
    assert ed.find('facilities',spoil_id)
    r.hold(1.4)
    r.press('重做',ed)
    assert ed.find('facilities',spoil_id) is None
    r.hold(2.0)

    station=next(f for f in ed.source['facilities'] if f['type']=='swap_station')
    station_id, fraction=station['id'],station['access_fraction']
    new_fraction=fraction+.18 if fraction<=.80 else fraction-.18
    r.caption('08  移动一座换电站','选中既有换电站，保留设施 ID。把同一接入道路上的比例改到新位置，再对齐坐标。')
    r.combo(ed.facilities,station_id)
    r.field(ed.fac_fraction,new_fraction)
    r.press('位置对齐接入点',ed)
    r.hold(1.6)
    r.caption('08  移动一座换电站','坐标和接入点都确认后，点击「应用修改」。若现场位置需要直接取点，也可用地图取位，再投影到指定道路。')
    old_xy=list(station['xy'])
    r.press('应用修改',ed)
    assert ed.find('facilities',station_id)['xy']!=old_xy
    r.hold(3.6)

    r.caption('09  检查与发布矿场版本','保存草稿，点击「检查连通性与迁移」，核对设施可达性及旧切片参数复用。')
    r.press('保存草稿',ed)
    r.press('检查连通性与迁移',ed)
    assert r.worker()['passed']
    r.hold(3.6)
    r.caption('09  检查与发布矿场版本','写明本次改动，再点击「发布新版本」。已保存的运行仍绑定各自的矿场版本。')
    r.field(ed.note,'示例地图：增设采煤点、移除剥离点、移动换电站、设置支路通行属性')
    r.press('发布新版本',ed)
    assert r.worker()['report']['passed']
    rev=w.project.current_revision
    assert rev>model0 and any(f['id']==coal_id for f in w.mine['facilities'])
    r.hold(3.6)

    r.tab(0)
    drop=next(f['id'] for f in w.mine['facilities'] if f['type']=='coal_unload')
    r.caption('10  查询运输路线','起点选示例采煤点，终点选原煤受料点，载荷选重载，点击「查询并高亮路线」。')
    r.combo(w.from_id,coal_id)
    r.combo(w.to_id,drop)
    r.combo(w.load,'loaded')
    r.press('查询并高亮路线')
    route=r.worker()
    assert route['distance_km']>0
    r.step('10  查询运输路线',f'路线已高亮。本例距离 {route["distance_km"]:.2f} km，预计通行 {route["travel_time_min"]:.1f} 分钟，SOC 需求 {route["soc_delta_pct"]:.2f} 个百分点。',4.0)
    return finish_workflow(r,p,project_file,rev,coal_id,spoil_id,station_id,route)


def finish_workflow(r,p,project_file,rev,coal_id,spoil_id,station_id,route):
    w=r.window
    r.tab(1)
    r.combo(w.preset,'ss_ambc')
    r.caption('11  配置并保存运营方案','示例为 100 辆矿车、10 台电铲、5 座换电站，每站 5 个周转名额，模拟班次为 8 小时。')
    for key,val in dict(truck_count=TRUCKS,shovel_count=10,station_count=5,
                        battery_packs_per_station=5,shift_min=SHIFT_MINUTES,seed=20880071).items():
        w.inputs[key].setValue(val)
    r.hold(3.4)
    r.caption('11  配置并保存运营方案','勾选「指定实际启用的电铲与换电站」，把一台原有采煤电铲替换为新增的示例采煤点。')
    if not w.product.explicit.isChecked():
        r.click(w.product.explicit)
    assert w.product.explicit.isChecked()
    shovel_list=w.product.shovel_list
    shovels={shovel_list.item(i).data(Qt.ItemDataRole.UserRole):shovel_list.item(i) for i in range(shovel_list.count())}
    shovels['FAC_001'].setCheckState(Qt.CheckState.Unchecked)
    shovels[coal_id].setCheckState(Qt.CheckState.Checked)
    shovel_list.scrollToItem(shovels[coal_id])
    shovel_list.setCurrentItem(shovels[coal_id])
    assert len(w.product.scenario()['active_shovel_ids'])==10
    r.hold(3.1)
    r.caption('11  配置并保存运营方案','确认新增采煤点已启用，再另存方案、保存当前配置并运行最终 SS-AMBC。')
    r.field(w.product.plan_name,'煤剥混合·100车示例')
    r.press('另存为方案')
    r.click(r.toolbutton('save'))
    r.click(r.toolbutton('run'))
    run=r.worker()
    return from_results(r,p,project_file,rev,coal_id,spoil_id,station_id,route,run)


def from_results(r,p,project_file,rev,coal_id,spoil_id,station_id,route,run):
    w=r.window
    r.tab(2)
    assert run['kpi']['total_tons']>0 and run['mine_revision']==rev
    assert run['parameters']['truck_count']==TRUCKS and run['parameters']['shift_min']==SHIFT_MINUTES
    run_id=run['run_id']
    r.step('12  查看结果并独立审计',
           f'班次结果已保存。总运量 {run["kpi"]["total_tons"]:,.0f} 吨，表里还有煤剥分项、到站 SOC 与等待。',4.0)
    r.caption('12  查看结果并独立审计','点「重新独立审计」，按保存的执行记录复查 SOC、资源、库存和固定停车点返场。')
    r.press('重新独立审计')
    audit=r.worker()
    assert audit['matches_saved']
    r.hold(3.5)

    r.tab(3)
    w.replay_views.setCurrentIndex(0)
    w.seek_replay_time(31*60)
    r.caption('13  三维与二维回放','拖动时间轴定位，按「播放」连续查看。三维可平移、旋转与缩放，二维适合看全图。')
    r.click(w.play_button)
    r.hold(4.0)
    r.click(w.play_button)
    w.replay_views.setCurrentIndex(1)
    r.hold(2.0)
    w.replay_views.setCurrentIndex(0)
    w.replay_lists.setCurrentIndex(0)
    r.caption('13  定位车辆和查看 SOC','点击车辆清单中的一行会定位该车。右侧查看 SOC、当前任务和位置，顶栏显示总车辆及已返场数。')
    table=w.vehicle_table
    idx=table.model().index(0,0)
    QTest.mouseClick(table.viewport(),Qt.MouseButton.LeftButton,pos=table.visualRect(idx).center())
    assert w.replay_3d.scene._selected
    r.hold(4.1)

    w.replay_lists.setCurrentIndex(1)
    r.caption('14  等待事件和瓶颈统计','等待事件可按车辆、类型和地点筛选。点一条记录，时间轴与车辆同步定位。')
    if w.wait_model.rowCount():
        idx=w.wait_model.index(0,0)
        QTest.mouseClick(w.wait_table.viewport(),Qt.MouseButton.LeftButton,pos=w.wait_table.visualRect(idx).center())
    r.hold(3.7)
    return from_bottlenecks(r,p,project_file,rev,coal_id,spoil_id,station_id,route,run)


def from_bottlenecks(r,p,project_file,rev,coal_id,spoil_id,station_id,route,run):
    w=r.window
    run_id=run['run_id']
    r.caption('14  等待事件和瓶颈统计','「瓶颈统计」分开展示行驶、装载、卸载、排队和换电。点击具体活动后可展开逐车明细。')
    r.click(w.bottleneck_button)
    bottleneck=w.bottleneck_dialog
    assert bottleneck.isVisible()
    r.hold(4.6)
    v=bottleneck.model.index(0,0)
    if v.isValid():
        QTest.mouseClick(bottleneck.detail.viewport(),Qt.MouseButton.LeftButton,pos=bottleneck.detail.visualRect(v).center())
    bottleneck.close()
    r.hold(2.0)

    r.tab(2)
    r.caption('15  费用与运量目标','示例电价 0.45 元/kWh，车时费 120 元、电铲台时费 420 元。电费和换电作业服务费分开计。')
    for key in ('energy_price_per_kwh','vehicle_fee_per_hour','shovel_fee_per_hour'):
        r.field(w.costs[key],FEES[key])
    r.hold(3.1)
    r.caption('15  费用与运量目标','站时费 70 元、周转名额时费 12 元、换电服务费 25 元/次，其余里程维护 1.20 元/km，不含轮胎。')
    for key in ('station_fee_per_hour','turnover_slot_fee_per_hour','swap_service_fee_per_event','maintenance_fee_per_km'):
        r.field(w.costs[key],FEES[key])
    for key,value in TARGETS.items():
        w.targets[key].setText(str(value))
    r.hold(3.0)
    r.caption('15  费用与运量目标','点击「重算费用」，软件按既有运量、里程、电量和换电次数重新计价，可看到示例单位费用。')
    run_file=w.project.root/'runs'/run_id/'result.json'
    run_digest=sha(run_file)
    r.press('重算费用 · 不重跑仿真')
    assert sha(run_file)==run_digest and w.valuation['total']>0
    r.hold(4.4)
    r.caption('16  导出结果报告','点击工具栏「导出报告」，选择项目的 reports 目录，生成 PDF、HTML、CSV 和 JSON。')
    r.file_dialog(lambda:r.click(r.toolbutton('export')),p.root/'reports')
    reports=list((p.root/'reports').glob('*.pdf'))
    assert reports and all(reports[0].with_suffix(ext).exists() for ext in ('.json','.html','.csv'))
    r.hold(2.8)

    r.tab(w.product.planning_index)
    r.caption('17  资源方案测算','两组均为 100 车，比较每站 5 个与 6 个电池周转名额。班次、种子和计费口径统一。')
    r.press('填入当前配置')
    r.field(w.product.axes['battery_packs_per_station'],'5,6')
    r.field(w.product.reps,1)
    r.field(w.product.seed,20880071)
    r.hold(2.5)
    r.caption('17  资源方案测算','点「创建并运行比较」，先核对计算规模。兼容的已有运行会复用，缺少的示例组合才新算。')
    r.modal(lambda:r.click(w.product.start_button), QMessageBox, lambda d:None,
            lambda d:r.click(d.button(QMessageBox.StandardButton.Yes)),2.5)
    limit=time.monotonic()+900
    r.hold(3.4)
    r.tick.stop()
    while w.product.running and time.monotonic()<limit:
        QTest.qWait(100)
    r.tick.start(round(1000/FPS))
    assert w.product.campaign['state']=='completed' and w.product.compare_table.rowCount()==2
    r.step('17  资源方案测算','查看两组车队的总运量、煤剥分项、最低到站 SOC、单位费用和目标状态。结论仅针对本次候选。',4.1)
    r.caption('18  查看归档对比矩阵','打开「归档对比矩阵」，从数据来源选择交通与短窗研究。选窄路协调可看历史方案和逐种子审计。')
    r.click(w.product.matrix_button)
    matrix=w.product.resource_matrix
    r.combo(matrix.source,'traffic')
    r.combo(matrix.road,'narrow')
    matrix.matrix.setCurrentCell(0,5)
    r.hold(3.5)
    r.caption('18  查看归档对比矩阵','选择「窄路压力测试」可对比常态、入口限容、预测误差扩大和两项叠加。点格查看该情景的四个种子。')
    r.combo(matrix.source,'narrow_stress')
    matrix.matrix.setCurrentCell(0,4)
    assert matrix.seeds.rowCount()==4
    r.hold(4.1)
    matrix.close()

    r.tab(w.product.study_index)
    r.step('19  研究实验资料','「研究实验」集中展示论文相关的道路、返场、载荷和轮胎磨耗研究。可切换专题，打开原报告或导出当前数据。',4.8)
    backup=close_workflow(r,p,project_file,rev,run_file,run_digest)
    return dict(project=str(project_file),revision=rev,created_coal_id=coal_id,removed_spoil_id=spoil_id,
                moved_swap_id=station_id,route_km=route['distance_km'],total_tons=run['kpi']['total_tons'],
                audit=run['audit']['passed'],jobs=r.job_results,reports=[str(path) for path in reports],
                backup=str(backup))


def close_workflow(r,p,project_file,rev,run_file,run_digest):
    w=r.window
    r.tab(w.product.home_index)
    backup=r.folder/'100车示例项目备份.zip'
    r.caption('20  备份项目','点击「备份项目」，选择项目目录外的位置，将配置、模型版本、草稿、运行和报告打包。')
    r.modal(lambda: r.file_dialog(lambda:r.press('备份项目'),backup),QMessageBox,lambda d:None,
            lambda d:r.click(d.button(QMessageBox.StandardButton.Ok)),2.0)
    assert backup.is_file()
    r.hold(2.5)

    sample=PROJECTS_HOME/'多日实车对照示例_V5/project.json'
    original_sample=sha(sample)
    r.caption('21  打开项目与实车对照','「打开项目」用于继续已有工作。选择项目文件夹里的 project.json。这里打开配套的多日实车对照样例。')
    r.file_dialog(lambda:r.click(r.toolbutton('open')),sample)
    assert w.project.file==sample
    r.tab(3)
    r.caption('21  打开项目与实车对照','在「实车与仿真对照」里载入多车多时段样例，查看有向路段时间、停留位置，以及换电前后 SOC。')
    w.replay_views.setCurrentIndex(w.history_tab)
    r.press('载入多车多时段样例',w.history_compare)
    r.hold(4.0)
    r.caption('22  多日标定核查','「多日标定核查」可筛选日期和换电站，按方向、载荷与时段比较偏差，辅助判断需重新标定的参数。')
    r.click(w.history_compare.review_button)
    review=w.history_compare.review_dialog
    assert review.isVisible()
    r.hold(4.5)
    review.close()
    assert sha(sample)==original_sample
    r.caption('23  重新打开示例项目','再次用「打开项目」选择示例的 project.json。已发布矿场版本、运行、计费和方案仍可继续使用。')
    r.file_dialog(lambda:r.click(r.toolbutton('open')),project_file)
    assert w.project.file==project_file and w.project.current_revision==rev
    assert sha(run_file)==run_digest and len(w.project.results())>=2
    r.hold(4.2)
    return backup


def resume_workflow(r,project_file, *, stage='configuration'):
    r.window.open_project(project_file)
    p=r.window.project
    base=read(p.model_dir(0)/'mine.json')
    old={f['id']:f for f in base['facilities']}
    published={f['id']:f for f in r.window.mine['facilities']}
    spoil_id=next(f['id'] for f in old.values() if f['id'] not in published)
    station_id=next(f['id'] for f in published.values()
                    if f['type']=='swap_station' and f['xy']!=old[f['id']]['xy'])
    jobs=[read(path) for path in (p.root/'jobs').glob('*.json')]
    latest=next(j for j in jobs if j['kind']=='route' and j['state']=='succeeded')
    route=read(p.root/latest['output'])
    r.tick.start(round(1000/FPS))
    common=(r,p,p.file,p.current_revision,'EXAMPLE_COAL_01',spoil_id,station_id,route)
    if stage=='configuration':
        return finish_workflow(*common)
    run=next(x for x in r.window.rows if x['parameters']['truck_count']==TRUCKS
             and x['parameters']['shift_min']==SHIFT_MINUTES)
    r.window.run_select.setCurrentIndex(r.window.rows.index(run))
    if stage=='results':
        return from_results(*common,run)
    r.tab(3)
    r.window.replay_views.setCurrentIndex(0)
    r.window.seek_replay_time(35*60)
    return from_bottlenecks(*common,run)


def resume_closing(r,project_file):
    r.window.open_project(project_file)
    p=r.window.project
    simulation=next(run for run in p.results() if run['parameters']['truck_count']==TRUCKS)
    run_file=p.root/'runs'/simulation['run_id']/'result.json'
    r.tick.start(round(1000/FPS))
    backup=close_workflow(r,p,p.file,p.current_revision,run_file,sha(run_file))
    return dict(project=str(p.file),revision=p.current_revision,backup=str(backup),audit=simulation['audit']['passed'],
                total_tons=simulation['kpi']['total_tons'])


def walk_extras(r, example_project, *, equipment_only=False):
    w = r.window
    r.tick.start(round(1000/FPS))
    r.caption('24  导出资源方案比较','打开示例项目，在「资源方案测算」中载入已保存的批次，可重算比较费用，也可单独导出方案比较报告。')
    r.file_dialog(lambda:r.click(r.toolbutton('open')),example_project)
    r.tab(w.product.planning_index)
    if w.product.campaign_select.count() > 0:
        w.product.campaign_select.setCurrentIndex(0)
        r.press('载入比较')
        r.press('重算比较费用')
        r.hold(2.1)
        r.file_dialog(lambda:r.press('导出比较报告'),example_project.parent/'reports')
        r.hold(2.8)
    r.caption('25  三维设备近景','从车辆列表或「定位设备」查看矿卡与设施。三维还可切换 SOC 着色、深色、道路标线和设备检视。')
    r.tab(3)
    w.replay_views.setCurrentIndex(0)
    w.seek_replay_time(25*60)
    v=w.replay_3d
    r.combo(v.color_mode,'soc')
    r.click(v.road_lines)
    r.combo(v.theme,'night')
    vid=next(iter(w.replay_vehicle_rows))
    v.locate_device('truck',vid)
    r.hold(4.0)
    r.combo(v.theme,'day')
    station=next(f['id'] for f in w.mine['facilities'] if f['type']=='swap_station')
    v.locate_device('facility',station)
    r.hold(3.5)
    if equipment_only:
        return dict(project=str(example_project), jobs=r.job_results)
    return walk_traffic(r)


def walk_traffic(r):
    from shutil import copytree, ignore_patterns

    w = r.window
    if not r.tick.isActive():
        r.tick.start(round(1000/FPS))
    sample=PROJECTS_HOME/'煤剥混合_V5道路规则示例'
    fixture=PROJECTS_HOME/('自定义交通_100车示例_'+time.strftime('%Y%m%d_%H%M%S'))
    sample_digest=sha(sample/'project.json')
    copytree(sample/'models',fixture/'models',ignore=ignore_patterns('*.writing'))
    settings=read(sample/'project.json')
    settings.update(name=fixture.name,last_result=None,costs=dict(FEES,swap_fee_includes_energy=False),targets=TARGETS)
    settings['scenario'].update(truck_count=TRUCKS,shift_min=SHIFT_MINUTES)
    settings['research_scenario']=dict(preset='custom',arm='platoon',truck_count=TRUCKS,
                                       shift_min=SHIFT_MINUTES,seed=711)
    write(fixture/'project.json',settings)
    for name in ('jobs','runs','reports','evaluations'):
        (fixture/name).mkdir()
    r.caption('26  运行自定义交通预设','交通情景使用配套示例矿场的副本。选择「自定义道路交通」后，仿真读取指定版本发布的通行属性。')
    r.file_dialog(lambda:r.click(r.toolbutton('open')),fixture/'project.json')
    r.tab(1)
    r.combo(w.preset,'custom')
    for key,value in dict(truck_count=TRUCKS,shift_min=SHIFT_MINUTES,seed=711).items():
        r.field(w.traffic_controls[key],value)
    r.press('保存研究方案')
    r.hold(3.5)
    r.caption('26  运行自定义交通预设','选择「运行所选研究预设」。完成后可看道路通行等待、会车限速增加的时间，以及返场与审计结果。')
    r.press('运行所选研究预设')
    result=r.worker()
    assert result['parameters']['preset']=='custom' and result['engine']=='traffic-research.v1'
    r.hold(4.2)
    r.caption('27  分轴轮胎磨耗','示例用单胎 9,000 元、参考寿命 5,000 小时。载荷指数和坡度系数采用情景参数，磨耗费用按执行路段估算。')
    r.combo(w.tyre_share,'central')
    for key,value in TYRE.items():
        r.field(w.tyre_controls[key],value)
    r.press('估算磨耗费用')
    report=r.worker()
    assert result['parameters']['truck_count']==TRUCKS and result['parameters']['shift_min']==SHIFT_MINUTES
    assert 'cost' in report and report['source_run']==result['run_id']
    r.hold(5.0)
    assert sha(sample/'project.json')==sample_digest
    return dict(project=str(fixture/'project.json'),audit=result['audit']['passed'],jobs=r.job_results)


def main():
    dest=Path(sys.argv[1]) if len(sys.argv)>1 else SOFTWARE_HOME/'操作演示'
    dest.mkdir(parents=True,exist_ok=True)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    app=QApplication([])
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.setFont(QFont('Microsoft YaHei UI',10))
    w=MainWindow()
    w.setFixedSize(WIDTH,BODY)
    w.show()
    QTest.qWait(500)
    errors=[]
    w.error=lambda e:errors.append(str(e))
    rec=Recorder(app,w,dest)
    try:
        if len(sys.argv)>3 and sys.argv[2]=='--resume':
            result=resume_workflow(rec,Path(sys.argv[3]))
        elif len(sys.argv)>3 and sys.argv[2]=='--post-run':
            result=resume_workflow(rec,Path(sys.argv[3]),stage='results')
        elif len(sys.argv)>3 and sys.argv[2]=='--bottlenecks':
            result=resume_workflow(rec,Path(sys.argv[3]),stage='bottlenecks')
        elif len(sys.argv)>3 and sys.argv[2]=='--closing':
            result=resume_closing(rec,Path(sys.argv[3]))
        elif len(sys.argv)>3 and sys.argv[2]=='--extra':
            result=walk_extras(rec,Path(sys.argv[3]))
        elif len(sys.argv)>3 and sys.argv[2]=='--equipment':
            result=walk_extras(rec,Path(sys.argv[3]),equipment_only=True)
        elif len(sys.argv)>2 and sys.argv[2]=='--traffic':
            result=walk_traffic(rec)
        else:
            result=walk(rec)
        assert not errors,errors
        rec.finish()
        path=rec.deliver()
        write(dest/'演示核验.json',dict(passed=True,video=str(path),duration_s=rec.frames/FPS,
              chapters=[{'at_s':round(start/FPS,1),'title':title} for start,_,title,_ in rec.captions],
              **result))
        print(path,flush=True)
    except Exception:
        rec.finish()
        rec.write_subtitles(rec.raw)
        write(dest/'演示核验.json',dict(passed=False,error=traceback.format_exc(),errors=errors,
              project=str(w.project.file) if w.project else None,frames=rec.frames))
        raise
    finally:
        w.close()


if __name__=='__main__':
    main()
