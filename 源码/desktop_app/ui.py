"""Qt Widgets workbench with native map, forms, jobs and replay."""
from bisect import bisect_right
from pathlib import Path
from locations import APP_VERSION
import gzip
import json
import math
import sys
import time
from worker_io import WorkerLogBuffer

from PySide6.QtCore import Qt, QProcess, QTimer, Signal, QPointF, QProcessEnvironment, QLockFile,QUrl
from PySide6.QtGui import QAction, QColor, QPen, QBrush, QPainter, QPainterPath, QTextDocument, QPageSize, QPdfWriter,QPolygonF,QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QDockWidget, QTreeWidget, QTreeWidgetItem,
    QTabWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton, QComboBox,
    QSpinBox, QDoubleSpinBox, QLineEdit, QTextEdit, QPlainTextEdit, QTableWidget,
    QTableWidgetItem, QHeaderView, QGroupBox, QSplitter, QGraphicsView, QGraphicsScene,
    QGraphicsItem, QFileDialog, QMessageBox, QDialog, QDialogButtonBox, QCheckBox,
    QProgressBar, QSlider, QAbstractItemView, QTableView)
from core import (ASSETS, BASE, DEFAULT_PROJECTS, CASE_NAMES, Project, METRICS,
                  read,write,evaluate,export_files,stamp)
from traffic_runtime import ARMS, CHECK_LABELS, NAMES, VERSION, inputs as traffic_inputs, scenario_revision, tyre_policy
from replay_events import legacy_wait_events, replay_clock
from replay_tables import WaitTableModel
from history_ui import HistoryComparison
from incident_plan import LABELS as INCIDENT_LABELS
from ordinary_mcf import CONFIGURED_RESOURCES, PRESET as ORDINARY_MCF

COLORS={'coal_shovel':'#167f83','overburden_shovel':'#b87530','coal_unload':'#6554a3',
        'spoil_dump':'#b18b3b','swap_station':'#4777be','parking':'#36495d'}
KINDS={'coal_shovel':'采煤电铲','overburden_shovel':'剥离电铲','coal_unload':'原煤受料点',
       'spoil_dump':'排土点','swap_station':'换电站','parking':'停车场'}
COST_NAMES={'energy_price_per_kwh':'电费','vehicle_fee_per_hour':'车辆费','shovel_fee_per_hour':'电铲费',
 'station_fee_per_hour':'站点费','turnover_slot_fee_per_hour':'电池周转名额费','swap_service_fee_per_event':'换电服务费','maintenance_fee_per_km':'维护费'}
STATE_NAMES={'to_loader':'空驶至电铲','loaded_haul':'重载运输','loading':'装载','unloading':'卸载','queue_load':'等待装载',
 'queue_dump':'等待卸载','queue_swap':'等待换电','swapping':'换电','to_swap':'驶向换电站','returning':'返场','idle':'待派',
 'dumping':'卸载','queue_unload':'等待卸载','parked':'已返场','dispatch_hold':'待派等待'}
STYLE='''QMainWindow,QDialog{background:#eef2f6;color:#233649} QWidget{font-family:"Microsoft YaHei UI";font-size:10pt}
QMenuBar,QToolBar{background:#fff;border-bottom:1px solid #d9e1e9} QToolBar{spacing:7px;padding:8px} QToolButton{padding:6px 10px}
QDockWidget{font-weight:600} QTreeWidget,QPlainTextEdit,QTextEdit,QTableWidget{background:white;border:1px solid #d9e1e9;alternate-background-color:#f3f6fa}
QTreeWidget::item{padding:6px} QTreeWidget::item:selected{background:#dbe9f7;color:#173d65}
QTabWidget::pane{border:1px solid #d9e1e9;background:#fff} QTabBar::tab{padding:10px 19px;background:#e8edf4;color:#456075}
QTabBar::tab:selected{background:white;color:#174b7d;border-top:3px solid #327bb7}
QGroupBox{background:white;border:1px solid #dce4ed;border-radius:4px;margin-top:13px;padding:15px;font-weight:600}
QGroupBox::title{subcontrol-origin:margin;left:12px;padding:0 5px;color:#2c4e6b}
QPushButton{background:#edf3f9;border:1px solid #b7c9da;border-radius:4px;padding:8px 14px;color:#214d73} QPushButton:hover{background:#dae9f7}
QPushButton:disabled{color:#9ba9b6;background:#eef1f4} QPushButton[primary="true"]{background:#286da3;color:white;border-color:#286da3}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox{background:#fff;border:1px solid #bccbd9;border-radius:3px;padding:6px;min-height:20px}
QHeaderView::section{background:#e8eff6;padding:7px;border:0;border-bottom:1px solid #c6d3e0;color:#314f68}
QStatusBar{background:#e5edf5} QProgressBar{border:1px solid #becdda;border-radius:3px;text-align:center;background:white} QProgressBar::chunk{background:#3b86ba}
'''


def number(value,decimals=2):
    return '—' if value is None else f'{value:,.{decimals}f}' if isinstance(value,(int,float)) else str(value)


def table(headers):
    t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers);t.setAlternatingRowColors(True)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.verticalHeader().hide();t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return t


def fill(t,rows):
    t.setRowCount(len(rows))
    for r,row in enumerate(rows):
        for c,value in enumerate(row):
            item=QTableWidgetItem(str(value));item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft);t.setItem(r,c,item)


class MapView(QGraphicsView):
    selected=Signal(dict)
    picked=Signal(list)
    frameChanged=Signal()
    def __init__(self):
        super().__init__();self.setScene(QGraphicsScene(self));self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor('#f7f9fc'));self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.route_item=None;self.vehicles={};self.mine=None;self.labels=[];self.pick_enabled=False
        self.incident_items={}
        self.content_rect=None;self._fit_on_resize=True;self._pan_start=None;self._drag_moved=False;self._selected_truck=''
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def resizeEvent(self,event):
        center=self.mapToScene(self.viewport().rect().center())
        super().resizeEvent(event)
        if getattr(self,'mine',None) is not None:
            if self._fit_on_resize:self.fit()
            else:self.centerOn(center);self.frameChanged.emit()

    def wheelEvent(self,event):
        scale=1.2 if event.angleDelta().y()>0 else 1/1.2
        if .005<self.transform().m11()*scale<20:self.scale(scale,scale)
        self._fit_on_resize=False
        self.update_labels()
        self.frameChanged.emit()

    def update_labels(self):
        for label in self.labels:label.setVisible(self.transform().m11()>.3)

    def mousePressEvent(self,event):
        if self.pick_enabled and event.button()==Qt.MouseButton.LeftButton:
            p=self.mapToScene(event.position().toPoint());self.picked.emit([p.x(),-p.y()]);return
        if event.button() in {Qt.MouseButton.LeftButton,Qt.MouseButton.MiddleButton,Qt.MouseButton.RightButton}:
            self._pan_start=event.position().toPoint();self._pan_center=self.mapToScene(self.viewport().rect().center());self._drag_moved=False
            self.setCursor(Qt.CursorShape.ClosedHandCursor);event.accept();return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self._pan_start is not None:
            position=event.position().toPoint()
            if (position-self._pan_start).manhattanLength()>5:self._drag_moved=True;self._fit_on_resize=False
            if self._drag_moved:
                delta=self.mapToScene(position)-self.mapToScene(self._pan_start)
                self.centerOn(self._pan_center-delta);self.frameChanged.emit()
            event.accept();return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self._pan_start is not None:
            if not self._drag_moved and event.button()==Qt.MouseButton.LeftButton:
                item=self.itemAt(event.position().toPoint())
                if item and item.data(0):self.selected.emit(item.data(0))
            self._pan_start=None;self.setCursor(Qt.CursorShape.OpenHandCursor);event.accept();return
        super().mouseReleaseEvent(event)

    def load(self,mine):
        self.scene().clear();self.route_item=None;self.vehicles={};self.labels=[];self.mine=mine;self._selected_truck=''
        self.incident_items={}
        self.shovel_items={}
        self.roads_by_id={road['id']:road for road in mine.get('roads',[])}
        pen=QPen(QColor('#8297ab'),1.3);pen.setCosmetic(True)
        for segment in mine['segments']:
            pts=segment['points_m'];path=QPainterPath(QPointF(pts[0][0],-pts[0][1]))
            for x,y in pts[1:]:path.lineTo(x,-y)
            direction=segment.get('direction','both')
            item_pen=QPen(QColor('#bb6770' if direction=='closed' else '#4d7495' if direction in {'ab','ba'} else '#8297ab'),1.3);item_pen.setCosmetic(True)
            if direction=='closed':item_pen.setStyle(Qt.PenStyle.DashLine)
            item=self.scene().addPath(path,item_pen);item.setData(0,{'kind':'道路切片',**segment});item.setToolTip(segment['segment_id']+' / '+direction)
            if direction in {'ab','ba'}:
                first,last=pts[0],pts[-1];mid=pts[len(pts)//2]
                arrow=self.scene().addPolygon(QPolygonF([QPointF(-5,-3),QPointF(5,0),QPointF(-5,3)]),QPen(Qt.PenStyle.NoPen),QBrush(QColor('#275e89')))
                arrow.setPos(mid[0],-mid[1]);arrow.setRotation(math.degrees(math.atan2(-(last[1]-first[1]),last[0]-first[0]))+(180 if direction=='ba' else 0));arrow.setZValue(2);arrow.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True)
        from mine_editor import cut
        from road_traffic import policy
        for road in self.roads_by_id.values():
            p=policy(road)
            if p['mode']=='ordinary' or road.get('direction')=='closed' or road.get('blocked'):
                continue
            info={'passing':('#168d84','双向减速会车'), 'single':('#c58223','单车道交替放行')}
            color,label=info[p['mode']]
            points=cut(road['points_m'],p['start_fraction'],p['end_fraction'])
            marker=self.road_overlay(points,color,3)
            marker.setToolTip(road['id']+' · '+label)
            marker.setData(0,{'kind':'道路','road_id':road['id'],**road})
        for f in mine['facilities']:
            x,y=f['xy'];item=self.scene().addEllipse(-5,-5,10,10,QPen(Qt.GlobalColor.white,1),QBrush(QColor(COLORS[f['type']])))
            if f.get('access_distance_m',0)>1:
                access=f['access_xy'];connector=QPen(QColor('#9aadb9'),1);connector.setCosmetic(True);connector.setStyle(Qt.PenStyle.DashLine)
                self.scene().addLine(x,-y,access[0],-access[1],connector)
            item.setPos(x,-y);item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True)
            item.setZValue(3);item.setData(0,{'kind':KINDS[f['type']],**f});item.setToolTip(f['label'])
            label=self.scene().addSimpleText(f['id'].replace('FAC_',''));label.setPos(x+35,-y-25);label.setBrush(QColor('#2d4358'));label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True);label.setZValue(4)
            self.labels.append(label)
            if f['type'].endswith('_shovel'):
                self.shovel_items[f['id']]=(item,label,x,y)
        self.content_rect=self.scene().itemsBoundingRect().adjusted(-160,-160,160,160)
        self.scene().setSceneRect(self.content_rect.adjusted(-self.content_rect.width(),-self.content_rect.height(),self.content_rect.width(),self.content_rect.height()));self.fit()

    def fit(self):
        if self.scene().items():self._fit_on_resize=True;self.fitInView(self.content_rect or self.scene().sceneRect(),Qt.AspectRatioMode.KeepAspectRatio);self.update_labels();self.frameChanged.emit()

    def move_shovels(self,positions):
        for fid,(item,label,_,_) in self.shovel_items.items():
            if fid in positions:
                x,y=positions[fid]
                item.setPos(x,-y);label.setPos(x+35,-y-25)

    def path(self,points,color='#e17b25'):
        if self.route_item:self.scene().removeItem(self.route_item);self.route_item=None
        if not points:return
        origin=self.mine['metadata']['origin_lonlat'];lat=math.radians(origin[1]);radius=self.mine['metadata']['earth_radius_m']
        projected=[(math.radians(p[0]-origin[0])*radius*math.cos(lat),-math.radians(p[1]-origin[1])*radius) for p in points]
        line=QPainterPath(QPointF(*projected[0]))
        for p in projected[1:]:line.lineTo(*p)
        pen=QPen(QColor(color),4);pen.setCosmetic(True)
        self.route_item=self.scene().addPath(line,pen);self.route_item.setZValue(5)

    def road_overlay(self,points,color,width):
        path=QPainterPath(QPointF(points[0][0],-points[0][1]))
        for x,y in points[1:]:
            path.lineTo(x,-y)
        pen=QPen(QColor(color),width);pen.setCosmetic(True)
        item=self.scene().addPath(path,pen)
        item.setZValue(2.5)
        return item

    def set_incidents(self,incidents):
        active={(r['kind'],r['target']):r for r in incidents}
        for key in self.incident_items.keys()-active.keys():
            for item in self.incident_items.pop(key):
                self.scene().removeItem(item)
        for key,value in active.items():
            target=value['target']
            if key not in self.incident_items:
                color='#cf840b' if value['kind']=='road_partial' else '#bb3137'
                road=self.roads_by_id.get(target)
                items=[]
                if road:
                    items.append(self.road_overlay(road['points_m'],color,5))
                origin=self.mine['metadata']['origin_lonlat']
                r=self.mine['metadata']['earth_radius_m']
                lng,lat=value['point']
                x=math.radians(lng-origin[0])*r*math.cos(math.radians(origin[1]))
                y=-math.radians(lat-origin[1])*r
                marker=self.scene().addEllipse(-8,-8,16,16,QPen(QColor(color),2.5),QBrush(QColor('#ffffff')))
                marker.setPos(x,y);marker.setZValue(8)
                marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True)
                self.incident_items[key]=items+[marker]
            for item in self.incident_items[key]:
                item.setToolTip(f"{value['label']}，预计剩余 {value['remaining_min']:.1f} 分钟")

    def truck(self,tid,lonlat,state,traffic_kind='',label=''):
        origin=self.mine['metadata']['origin_lonlat'];radius=self.mine['metadata']['earth_radius_m']
        x=math.radians(lonlat[0]-origin[0])*radius*math.cos(math.radians(origin[1]));y=-math.radians(lonlat[1]-origin[1])*radius
        if tid not in self.vehicles:
            item=self.scene().addRect(-4,-3,8,6,QPen(Qt.GlobalColor.white,1),QBrush(QColor('#dd6039')));item.setZValue(10);item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True);self.vehicles[tid]=item
        item=self.vehicles[tid];item.setPos(x,y);item.setToolTip(str(tid)+' / '+(label or state))
        color={'passing':'#168d84','single_wait':'#c58223','incident_wait':'#773985','breakdown':'#d33f42'}.get(traffic_kind)
        item.setBrush(QColor(color or ('#d65a32' if state=='loaded_haul' else '#236c9e')))

    def highlight_truck(self,tid):
        if self._selected_truck in self.vehicles:
            old=self.vehicles[self._selected_truck];old.setPen(QPen(Qt.GlobalColor.white,1));old.setZValue(10)
        self._selected_truck=tid
        if tid in self.vehicles:
            item=self.vehicles[tid];item.setPen(QPen(QColor('#fbbd2c'),2.5));item.setZValue(11)

    def locate_truck(self,tid):
        if tid not in self.vehicles:return
        self.highlight_truck(tid);self._fit_on_resize=False
        self.centerOn(self.vehicles[tid]);self.frameChanged.emit()

    def vehicles_in_frame(self):
        rect=self.viewport().rect()
        return sum(rect.contains(self.mapFromScene(item.scenePos())) for item in self.vehicles.values())


class NewProjectDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.setWindowTitle('新建矿场项目');self.resize(510,230)
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.name=QLineEdit('矿山运营项目_'+time.strftime('%m%d_%H%M%S'));self.folder=QLineEdit(str(DEFAULT_PROJECTS));self.case=QComboBox()
        for k,v in CASE_NAMES.items():self.case.addItem(v,k)
        form.addRow('项目名称',self.name);row=QHBoxLayout();row.addWidget(self.folder);b=QPushButton('浏览');row.addWidget(b)
        b.clicked.connect(self.browse);form.addRow('项目目录（D盘）',row);form.addRow('矿场模板',self.case)
        layout.addWidget(QLabel('模板包含冻结地图与最终SS-AMBC配置，项目和运行结果独立保存。'))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
    def browse(self):
        d=QFileDialog.getExistingDirectory(self,'选择D盘项目目录',self.folder.text())
        if d:self.folder.setText(d)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle(f'矿山运营决策工作台 V{APP_VERSION}');self.resize(1460,950);self.setMinimumSize(1100,760)
        self.setStyleSheet(STYLE);self.project=None;self.project_lock=None;self.process=None;self.job=None;self.result=None;self.valuation=None;self.tyre_valuation=None;self.replay=None;self.traffic_replay=None;self.rows=[];self.cancel_requested=False
        self.rerun_replay=None
        self.tabs=QTabWidget();self.setCentralWidget(self.tabs)
        self.actions={};self.build_actions();self.build_tree();self.build_route();self.build_scenario();self.build_results();self.build_replay()
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.details.setPlaceholderText('选择道路或设施，查看几何、工况与来源信息。')
        dock=QDockWidget('对象属性与来源',self);dock.setWidget(self.details);self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,dock);dock.setMinimumWidth(235)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(1000)
        bottom=QDockWidget('计算任务与诊断',self);bottom.setWidget(self.log);self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea,bottom);bottom.setMinimumHeight(90);self.resizeDocks([bottom],[110],Qt.Orientation.Vertical)
        self.progress=QProgressBar();self.progress.setRange(0,100);self.progress.setFixedWidth(220);self.statusBar().addPermanentWidget(self.progress)
        self.status=QLabel('新建或打开D盘矿场项目');self.statusBar().addWidget(self.status,1)
        self.poller=QTimer(self);self.poller.setInterval(400);self.poller.timeout.connect(self.poll_job)
        self.play_timer=QTimer(self);self.play_timer.setInterval(40);self.play_timer.timeout.connect(self.advance_replay);self.play_head=0.;self.play_last=0.
        from editor_ui import MineEditor
        self.editor=MineEditor(self);self.tabs.addTab(self.editor,'道路与设施编辑')
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(self.sync_navigation)
        view_menu=self.menuBar().addMenu('视图')
        for d in self.findChildren(QDockWidget):view_menu.addAction(d.toggleViewAction())
        restore=view_menu.addAction('恢复窗口布局');restore.triggered.connect(self.restore_window_layout)
        from product_ui import ProductWorkspace
        self.product=ProductWorkspace(self);self.product.attach_scenario()
        self.add_study_navigation(self.tree.topLevelItem(0))
        self.refresh_enabled()

    def guarded(self,fn):
        try:fn()
        except Exception as e:self.error(e)

    def error(self,e):
        self.log.appendPlainText('错误：'+str(e));QMessageBox.warning(self,'操作未完成',str(e))

    def build_actions(self):
        toolbar=self.addToolBar('项目与计算');toolbar.setMovable(False)
        entries=[('new','新建项目',self.new_project,'Ctrl+N'),('open','打开项目',self.choose_project,'Ctrl+O'),
                 ('save','保存方案',self.save_scenario,'Ctrl+S'),('run','运行SS-AMBC',self.run_scenario,'F5'),
                 ('cancel','取消任务',self.cancel_job,None),('audit','独立审计',self.audit_result,None),('export','导出报告',self.export_result,None)]
        menu=self.menuBar().addMenu('项目与运行')
        for key,label,fn,shortcut in entries:
            a=QAction(label,self);a.triggered.connect(lambda checked=False,f=fn:self.guarded(f))
            if shortcut:a.setShortcut(shortcut)
            toolbar.addAction(a);menu.addAction(a);self.actions[key]=a
        help_menu=self.menuBar().addMenu('帮助');about=help_menu.addAction('打开操作说明书');about.setShortcut('F1');about.triggered.connect(self.open_manual)
        quick=help_menu.addAction('快速说明')
        quick.triggered.connect(lambda:QMessageBox.information(self,'快速说明','通过左侧导航打开“运营方案”，选择 SS-AMBC 或三种交通研究预设。原 SS-AMBC 仍可由工具栏直接运行。\n\n运行后可审计、回放、重算费用和导出。完整说明书可按 F1 打开。'))
        visuals=help_menu.addAction('三维显示说明')
        visuals.triggered.connect(lambda:QMessageBox.information(self,'三维显示说明','左键按“拖动”模式平移或旋转，中/右键平移，滚轮缩放。点击车辆查看 SOC、任务和通行状态。\n\n车辆标签区分会车限速、单车道放行、路口等待、下游堵塞与跟车等待。回放按各次运行的矿场版本显示。'))

    def open_manual(self):
        from locations import SOFTWARE_HOME
        file=next((p for p in [SOFTWARE_HOME/'V5.1道路规则说明.html',SOFTWARE_HOME/'V5操作说明.html',BASE/'软件使用说明书.docx'] if p.exists()),None)
        if file:QDesktopServices.openUrl(QUrl.fromLocalFile(str(file)))
        else:QMessageBox.information(self,'操作说明书','请在软件根目录查找 V5 操作说明。')

    def restore_window_layout(self):
        if getattr(self,'focus_3d_state',None) is not None:self.toggle_3d_focus()
        for dock in self.findChildren(QDockWidget):dock.show()

    def sync_navigation(self,index):
        if self.rerun_replay:self.refresh_enabled()
        if not hasattr(self,'tree') or not self.tree.topLevelItemCount():return
        root=self.tree.topLevelItem(0)
        for i in range(root.childCount()):
            item=root.child(i)
            if item.data(0,Qt.ItemDataRole.UserRole)==index:self.tree.setCurrentItem(item);break

    def build_tree(self):
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.itemClicked.connect(self.tree_clicked)
        dock=QDockWidget('矿场项目',self);dock.setWidget(self.tree);dock.setMinimumWidth(205);self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea,dock)
        QTreeWidgetItem(self.tree,['尚未打开项目'])

    def add_study_navigation(self, parent):
        item = QTreeWidgetItem(parent, ['研究实验'])
        item.setData(0, Qt.ItemDataRole.UserRole, self.product.study_index)
        parent.setExpanded(True)

    def update_tree(self):
        self.tree.clear();p=self.project;root=QTreeWidgetItem(self.tree,[p.meta['name']]);root.setExpanded(True)
        for title,tab in [('运营总览',5),('历史数据',7),('矿场与路线',0),('车辆与工况',self.product.vehicle_index),('运营方案',1),('资源方案测算',6),('运行与费用',2),('执行回放与审计',3),('道路与设施编辑',4)]:
            item=QTreeWidgetItem(root,[title]);item.setData(0,Qt.ItemDataRole.UserRole,tab)
        self.add_study_navigation(root)
        self.sync_navigation(self.tabs.currentIndex())

    def tree_clicked(self,item,column):
        data=item.data(0,Qt.ItemDataRole.UserRole)
        if isinstance(data,int):self.tabs.setCurrentIndex(data)

    def show_details(self,value):
        if value.get('kind')=='矿卡':
            speed='\n通行速度：'+number(value['speed_kmh'],1)+' km/h' if value.get('speed_kmh') is not None else ''
            self.details.setPlainText('矿卡 '+value['id']+'\n\nSOC：'+number(value['soc'],2)+'%\n状态：'+value['stateLabel']+speed+'\n任务：'+value['task']+'\n位置 / 目标：'+value['location']+'\n\n位置和SOC按已执行事件及当前回放时刻重建。')
            return
        if 'audit' in value:
            audit=value['audit'];lines=['独立回放检查','', '检查结果：'+('通过' if audit['passed'] else '未通过'),
                '违规数量：'+str(audit.get('violation_count',0)), '与保存记录一致：'+('是' if value.get('matches_saved') else '否')]
            labels={'minimum_soc_pct':'最低SOC %','minimum_transport_reserve_margin_pct':'运输预留裕度 百分点',
                    'minimum_swap_arrival_margin_pct':'到站预留裕度 百分点','minimum_return_margin_pct':'返场预留裕度 百分点',
                    'minimum_resource_gap_min':'最小资源间隔 min','minimum_pack_ready_margin_min':'电池就绪裕度 min'}
            lines+=['', '执行裕度']+[label+'：'+number(audit['margins'].get(key),3) for key,label in labels.items()]
            if audit.get('checks_scope'):
                lines=lines[:5]+['','研究审计项目']+[CHECK_LABELS.get(key,key) for key in audit['checks_scope']]
                if audit.get('error_counts'):
                    lines+=['', '错误类别']+[f'{key}：{n}' for key,n in audit['error_counts'].items()]
            self.details.setPlainText('\n'.join(lines));return
        labels={'kind':'对象类型','id':'设施编号','label':'名称','segment_id':'切片编号','road_id':'道路编号','distance_m':'长度 m',
                'grade_ab_pct':'正向坡度 %','grade_ba_pct':'反向坡度 %','from_node':'起始节点','to_node':'终止节点',
                'distance_km':'路线距离 km','travel_time_min':'移动时间 min','soc_delta_pct':'SOC需求 百分点',
                'equivalent_energy_kwh_assumed':'容量换算电量 kWh','capacity_kwh':'换算容量 kWh','node_id':'接入节点','elevation_source':'高程来源'}
        lines=[f'{label}：{number(value[key],4)}' for key,label in labels.items() if key in value]
        if 'source_distance_m' in value:lines+=['','参数来源长度 m']+[f'{k}：{v:.2f}' for k,v in value['source_distance_m'].items()]
        if 'segment_id' in value and hasattr(self,'query_lookup'):
            r=self.query_lookup.get(value['segment_id'],{})
            lines+=['','参考工况：电牛145 / 重载 / 正向','移动时间 min：'+number(r.get('travel_time_min'),3),
                    'SOC需求 百分点：'+number(r.get('soc_delta_pct'),4),'来源：'+str(r.get('source','未知')),
                    '电量按当前800 kWh换算，原参照容量独立保留。']
        self.details.setPlainText('\n'.join(lines) if lines else json.dumps(value,ensure_ascii=False,indent=2))

    def build_route(self):
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(14,14,14,14)
        self.project_title=QLabel('矿场地图与路线需求');self.project_title.setStyleSheet('font-size:17pt;font-weight:600;color:#254968');layout.addWidget(self.project_title)
        row=QHBoxLayout();self.from_id=QComboBox();self.to_id=QComboBox();self.load=QComboBox();self.load.addItem('重载','loaded');self.load.addItem('空载','empty')
        row.addWidget(QLabel('起点'));row.addWidget(self.from_id,1);row.addWidget(QLabel('终点'));row.addWidget(self.to_id,1);row.addWidget(self.load)
        b=QPushButton('查询并高亮路线');b.setProperty('primary',True);b.clicked.connect(lambda:self.guarded(self.query_route));row.addWidget(b)
        fit=QPushButton('全图');fit.clicked.connect(lambda:self.map.fit());row.addWidget(fit);layout.addLayout(row)
        self.route_summary=QLabel('车型：电牛145 / 800 kWh。请选择设施查询路线。');self.route_summary.setWordWrap(True);layout.addWidget(self.route_summary)
        self.map=MapView();self.map.selected.connect(self.show_details);layout.addWidget(self.map,1)
        from route_lens import RoutePanel
        self.route_panel=RoutePanel(self,layout,row)
        legend=QLabel('　'.join(f'<span style="color:{color}">●</span> {KINDS[kind]}' for kind,color in COLORS.items())+'　橙色：查询路线　青色：减速会车　金色：单车道');legend.setWordWrap(True);legend.setStyleSheet('color:#5b6f82;font-size:9pt');layout.addWidget(legend)
        note=QLabel('地图支持缩放、拖动和对象查询。扩展道路参数含迁移估计，高程为情景值；SOC与当前容量换算电量分开保存。');note.setWordWrap(True);layout.addWidget(note)
        self.tabs.addTab(panel,'矿场与路线')

    def build_scenario(self):
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(20,15,20,15)
        title=QLabel('运营方案与仿真预设');title.setStyleSheet('font-size:17pt;font-weight:600;color:#254968');layout.addWidget(title)
        presets=QGroupBox('可运行预设');preset_form=QFormLayout(presets);layout.addWidget(presets)
        self.preset=QComboBox()
        for key,label in NAMES.items():self.preset.addItem(label,key)
        preset_form.addRow('仿真模式',self.preset)
        self.preset_note=QLabel();self.preset_note.setWordWrap(True);preset_form.addRow(self.preset_note)
        preset_form.addRow(QLabel('仅查看归档的研究方案在「资源方案测算 → 归档对比矩阵」。'))
        self.traffic_panel=QGroupBox('研究情景参数');traffic_form=QFormLayout(self.traffic_panel);layout.addWidget(self.traffic_panel)
        self.traffic_arm=QComboBox()
        for key,label in ARMS.items():self.traffic_arm.addItem(label,key)
        traffic_form.addRow('路口与窄路方案',self.traffic_arm)
        self.traffic_controls={}
        self._pre_eta_resources=None
        for key,label,low,high,default in [('truck_count','矿车数量',1,100,100),('shift_min','班次时长 min',120,1260,1260),('seed','随机种子',0,2147483647,17)]:
            c=QSpinBox();c.setRange(low,high);c.setValue(default);traffic_form.addRow(label,c);self.traffic_controls[key]=c
        note=QLabel('使用配套煤剥混合设施及物理能耗模型。电铲、换电站和每站电池分别固定为 10、5、5。');note.setWordWrap(True);traffic_form.addRow(note)
        incidents=QHBoxLayout()
        self.incident_button=QPushButton('配置故障与维修事件')
        self.incident_button.clicked.connect(lambda:self.guarded(self.edit_incidents))
        self.incident_status=QLabel('未启用')
        self.incident_status.setWordWrap(True)
        self.incident_plan=[]
        incidents.addWidget(self.incident_button);incidents.addWidget(self.incident_status,1)
        traffic_form.addRow(incidents)
        traffic_actions=QHBoxLayout();save_traffic=QPushButton('保存研究方案');save_traffic.clicked.connect(lambda:self.guarded(self.save_traffic_scenario));traffic_actions.addWidget(save_traffic)
        run_traffic=QPushButton('运行所选研究预设');run_traffic.setProperty('primary',True);run_traffic.clicked.connect(lambda:self.guarded(self.run_traffic));traffic_actions.addWidget(run_traffic);traffic_form.addRow(traffic_actions)
        legacy=QWidget();layout.addWidget(legacy);layout.addStretch();self.legacy_panel=legacy;layout=QVBoxLayout(legacy);layout.setContentsMargins(0,0,0,0)
        group=QGroupBox('运输与补能资源');form=QFormLayout(group);self.inputs={}
        from vehicle_load import BATTERY_KWH,BOX_M3,CURB_T,GROSS_T,PAYLOAD_T,SOURCE
        vehicle=QLabel(f'DN145 · {PAYLOAD_T} t/趟 · {BATTERY_KWH} kWh · {BOX_M3} m³。'
                       f'按总质量 {GROSS_T} t 减整备质量 {CURB_T} t 计算。<a href="{SOURCE}">厂商产品页</a>')
        vehicle.setWordWrap(True);vehicle.setOpenExternalLinks(True);form.addRow('新运行车辆',vehicle)
        specs=[('truck_count','矿车数量',1,300,100),('shovel_count','电铲数量',1,10,10),('station_count','换电站数量',1,5,5),
               ('battery_packs_per_station','每站电池周转名额',1,20,5),('shift_min','班次时长 min',30,4320,1260),('seed','环境随机种子',0,2147483647,20885001)]
        for key,label,low,high,default in specs:
            control=QDoubleSpinBox() if key=='shift_min' else QSpinBox();control.setRange(low,high);control.setValue(default);form.addRow(label,control);self.inputs[key]=control
        layout.addWidget(group)
        self.policy_info=QPlainTextEdit();self.policy_info.setReadOnly(True);self.policy_info.setMaximumHeight(200);layout.addWidget(self.policy_info)
        text=QLabel('车辆为电牛145、800 kWh，换电基准6 min，0—100%参考充电75 min。资源数量从本矿既有位置中选取。运行保留完整常态联合波动、安全约束、固定停车点与返场要求。修改资源属于条件性场景测算，不自动获得原研究配置的有效性结论。');text.setWordWrap(True);layout.addWidget(text)
        row=QHBoxLayout();save=QPushButton('保存方案');save.clicked.connect(lambda:self.guarded(self.save_scenario));run=QPushButton('运行最终SS-AMBC');run.setProperty('primary',True);run.clicked.connect(lambda:self.guarded(self.run_scenario));row.addStretch();row.addWidget(save);row.addWidget(run);layout.addLayout(row);layout.addStretch()
        self.tabs.addTab(panel,'运营方案')
        self.preset.currentIndexChanged.connect(self.change_preset)
        self.change_preset()

    def change_preset(self):
        mode=self.preset.currentData()
        self.legacy_panel.setVisible(mode=='ss_ambc')
        self.traffic_panel.setVisible(mode!='ss_ambc')
        self.traffic_panel.layout().setRowVisible(self.traffic_arm,mode not in {'custom',ORDINARY_MCF})
        self.incident_button.setVisible(mode=='custom');self.incident_status.setVisible(mode=='custom')
        self.traffic_arm.setEnabled(mode=='traffic')
        if mode in {'dispatch','full'}:self.traffic_arm.setCurrentIndex(self.traffic_arm.findData('platoon'))
        fixed=('truck_count','shift_min')
        if mode==ORDINARY_MCF:
            if self._pre_eta_resources is None:
                self._pre_eta_resources={k:self.traffic_controls[k].value() for k in fixed}
            for k in fixed:self.traffic_controls[k].setValue(CONFIGURED_RESOURCES[k])
        elif self._pre_eta_resources is not None:
            for k,value in self._pre_eta_resources.items():self.traffic_controls[k].setValue(value)
            self._pre_eta_resources=None
        for k in fixed:self.traffic_controls[k].setEnabled(mode!=ORDINARY_MCF)
        self.preset_note.setText({
            'custom':'使用当前已发布矿场的道路属性。未指定道路按普通双向，特殊路段请在道路编辑器中设置并发布。',
            'ss_ambc':'原 SS-AMBC：基于微批释放与最小费用流分配，沿用原常态联合波动和任务链保护。',
            'traffic':'使用冻结路网和原 3 个窄路压力区间，可选不同放行方式。',
            'dispatch':'使用冻结压力路网，启用分批发车和电铲分流。',
            'full':'使用冻结压力路网，并启用补能前瞻、装载复核和固定停车点返场。',
            ORDINARY_MCF:'普通双向道路、无故障。按到铲预测、预计车流与装载时隙选择改派候选，并保留任务链检查。对照见「资源方案测算 → 归档对比矩阵」。'}[mode])

    def update_incident_status(self):
        self.incident_status.setText('　'.join(INCIDENT_LABELS[z['kind']] for z in self.incident_plan) or '未启用')

    def edit_incidents(self):
        if not self.project:
            raise ValueError('请先打开项目。')
        from incident_ui import IncidentDialog
        from traffic_runtime import MODEL
        enabled={f['id'] for f in read(MODEL/'mine.json')['facilities']}
        dialog=IncidentDialog(self.mine,self.traffic_controls['shift_min'].value(),self.incident_plan,enabled,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.incident_plan=dialog.rows
            self.update_incident_status()

    def save_traffic_scenario(self):
        if not self.project:raise ValueError('请先打开 V5 煤剥混合示例或兼容项目')
        options=dict(preset=self.preset.currentData(),arm=self.traffic_arm.currentData(),
                     **{key:c.value() for key,c in self.traffic_controls.items()})
        if options['preset']=='custom':
            options['incidents']=self.incident_plan
        revision=scenario_revision(self.project,options['preset'])
        options=traffic_inputs(self.project,revision,options)
        if options['preset']=='custom':
            self.project.meta['custom_incidents']=options.get('incidents',[])
        self.project.meta['research_scenario']=options
        self.project.save();self.status.setText(f'方案已保存 · 使用矿场 r{revision:04d}')
        return options

    def run_traffic(self):
        options=self.save_traffic_scenario()
        revision=scenario_revision(self.project,options['preset'])
        if options['preset']==ORDINARY_MCF:
            from traffic_runtime import ROOT
            from core import sha
            digest=sha(ROOT/'ordinary_mcf_manifest.json')
            for index,result in enumerate(self.rows):
                if (result['mine_revision']==revision and result['parameters']==options
                        and result.get('ordinary_mcf_manifest_sha256')==digest and result['audit']['passed']
                        and sha(self.project.path(result['replay_file']))==result['replay_sha256']):
                    self.run_select.setCurrentIndex(index)
                    self.select_result(index)
                    self.tabs.setCurrentIndex(2)
                    self.status.setText('已打开相同模型和种子的既有结果。')
                    return
        self.submit('traffic_run',{'research':options,'mine_revision':revision})

    def build_results(self):
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(14,14,14,14)
        row=QHBoxLayout();row.addWidget(QLabel('已保存运行'));self.run_select=QComboBox();self.run_select.currentIndexChanged.connect(self.select_result);row.addWidget(self.run_select,1)
        audit=QPushButton('重新独立审计');audit.clicked.connect(lambda:self.guarded(self.audit_result));row.addWidget(audit);layout.addLayout(row)
        splitter=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(splitter,1)
        left=QWidget();ll=QVBoxLayout(left);self.result_status=QLabel('运行完成后显示结果');self.result_status.setWordWrap(True);ll.addWidget(self.result_status)
        self.result_table=table(['指标','数值']);ll.addWidget(self.result_table);splitter.addWidget(left)
        right=QWidget();rl=QVBoxLayout(right)
        self.detailed_cost_button=QPushButton('固定与可变费用（论文口径）')
        self.detailed_cost_button.setProperty('primary',True)
        self.detailed_cost_button.clicked.connect(lambda:self.guarded(self.show_detailed_cost))
        rl.addWidget(self.detailed_cost_button)
        cost_group=QGroupBox('简式费用与运量目标（可留空）');form=QFormLayout(cost_group);self.costs={}
        for key,label in [('energy_price_per_kwh','电价 / kWh'),('vehicle_fee_per_hour','车辆费 / 车·h'),('shovel_fee_per_hour','电铲费 / 台·h'),
                          ('station_fee_per_hour','站点费 / 站·h'),('turnover_slot_fee_per_hour','周转名额费 / 名额·h'),
                          ('swap_service_fee_per_event','换电服务费 / 次'),('maintenance_fee_per_km','维护费 / km')]:
            c=QLineEdit();c.setPlaceholderText('未计入');form.addRow(label,c);self.costs[key]=c
        self.bundle_fee=QCheckBox('换电服务费已包含电费');form.addRow(self.bundle_fee)
        self.targets={}
        for key,label in [('total_tons','总运输量目标 t'),('coal_tons','采煤目标 t'),('spoil_tons','剥离目标 t')]:
            c=QLineEdit();c.setPlaceholderText('未设置');form.addRow(label,c);self.targets[key]=c
        rl.addWidget(cost_group);b=QPushButton('重算费用 · 不重跑仿真');b.setProperty('primary',True);b.clicked.connect(lambda:self.guarded(self.reprice));rl.addWidget(b)
        self.cost_summary=QLabel('留空项目不视为免费，费用评价引用已保存运行。');self.cost_summary.setWordWrap(True);rl.addWidget(self.cost_summary);rl.addStretch();splitter.addWidget(right);splitter.setSizes([450,340])
        self.tyre_group=QGroupBox('分轴轮胎磨耗情景');tyre_row=QHBoxLayout(self.tyre_group);layout.addWidget(self.tyre_group)
        self.tyre_share=QComboBox()
        for key,label in [('central','中央载荷分配'),('rear_light','后轴较轻'),('rear_heavy','后轴较重')]:self.tyre_share.addItem(label,key)
        tyre_row.addWidget(self.tyre_share)
        self.tyre_controls={}
        for key,label,max_value,value in [('price','单胎单价',10000000,8000),('life','参考寿命 h',1000000,4000),('power','载荷指数',3,2),('grade_weight','坡度系数',1,.25)]:
            c=QDoubleSpinBox();c.setRange(1 if key in {'life','power'} else 0,max_value);c.setValue(value);tyre_row.addWidget(QLabel(label));tyre_row.addWidget(c);self.tyre_controls[key]=c
        b=QPushButton('估算磨耗费用');b.clicked.connect(lambda:self.guarded(self.price_tyres));tyre_row.addWidget(b)
        self.tyre_summary=QLabel();self.tyre_summary.setWordWrap(True);layout.addWidget(self.tyre_summary)
        self.tyre_group.hide();self.tyre_summary.hide()
        self.tabs.addTab(panel,'结果与费用')

    def show_detailed_cost(self):
        if not self.result:
            raise ValueError('请先选择已经保存的班次')
        from paper_cost_ui import CostDialog
        CostDialog(self,self.project,self.result).exec()

    def build_replay(self):
        panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(14,14,14,14)
        row=QHBoxLayout();self.replay_mode=QComboBox();self.replay_mode.addItems(['历史运行回放','当前地图预览']);self.replay_mode.currentIndexChanged.connect(self.switch_replay_mode);row.addWidget(self.replay_mode)
        self.play_button=QPushButton('播放');self.play_button.clicked.connect(self.toggle_play);row.addWidget(self.play_button)
        self.speed=QComboBox()
        for n in [1,10,60,300,600]:self.speed.addItem(str(n)+'×',n)
        self.speed.setCurrentIndex(3);row.addWidget(self.speed);self.replay_clock=QLabel('00:00:00.0');self.replay_clock.setToolTip('从班次开始计时');row.addWidget(self.replay_clock);self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,12600);self.slider.valueChanged.connect(self.render_replay);self.slider.sliderMoved.connect(self.seek_playback);row.addWidget(self.slider,1);layout.addLayout(row)
        self.close_rerun_button=QPushButton('返回项目回放')
        self.close_rerun_button.clicked.connect(lambda:self.guarded(self.close_rerun_replay))
        self.close_rerun_button.hide();row.addWidget(self.close_rerun_button)
        stats=QHBoxLayout()
        self.fleet_summary=QLabel();self.fleet_summary.setStyleSheet('padding:4px 8px;color:#214d73;font-weight:600')
        self.fleet_summary.setToolTip('画面内车辆按车辆中心是否落入当前二维或三维视口统计。三维设备检视仅计显示中的车辆。')
        stats.addWidget(self.fleet_summary,1)
        self.bottleneck_button=QPushButton('瓶颈统计')
        self.bottleneck_button.clicked.connect(lambda:self.guarded(self.show_bottlenecks))
        self.bottleneck_button.setEnabled(False);stats.addWidget(self.bottleneck_button)
        fit=QPushButton('全景');fit.clicked.connect(self.fit_replay);stats.addWidget(fit,0,Qt.AlignmentFlag.AlignRight)
        layout.addLayout(stats)
        self.replay_time_s=0.
        self.replay_total=0
        self.replay_returned=0
        self.replay_vehicle_rows={}
        split=QSplitter(Qt.Orientation.Vertical);layout.addWidget(split,1);self.replay_map=MapView();self.replay_map.selected.connect(self.show_details)
        from view3d import Mine3DView
        self.replay_3d=Mine3DView();self.replay_3d.setMinimumHeight(330);self.replay_3d.selected.connect(self.show_details);self.replay_3d.focusRequested.connect(self.toggle_3d_focus)
        from work_review import WorkReview
        self.work_review=WorkReview(self)
        self.replay_3d.layout().insertWidget(1,self.work_review)
        self.review_toggle=QPushButton('作业复盘')
        self.review_toggle.setCheckable(True)
        self.review_toggle.toggled.connect(self.work_review.setVisible)
        self.review_toggle.toggled.connect(lambda b:None if b else self.work_review.loop.setChecked(False))
        self.review_toggle.clicked.connect(lambda b:self.work_review.sync() if b else None)
        self.replay_3d.layout().itemAt(0).layout().insertWidget(2,self.review_toggle)
        from route_lens import setup_review
        setup_review(self)
        self.replay_views=QTabWidget();self.replay_views.addTab(self.replay_3d,'三维矿区');self.replay_views.addTab(self.replay_map,'二维回放');split.addWidget(self.replay_views)
        self.history_compare=HistoryComparison(self,MapView,table,fill)
        self.history_tab=self.replay_views.addTab(self.history_compare,'实车与仿真对照')
        self.replay_views.setTabEnabled(self.history_tab,False)
        self.replay_lists=QTabWidget();split.addWidget(self.replay_lists);split.setSizes([470,230])
        self.vehicle_table=table(['车辆','时刻','状态','回放 SOC (%)','位置／任务'])
        self.vehicle_table.setToolTip('本次回放的全部车辆。点击一行在当前地图定位。')
        self.replay_lists.addTab(self.vehicle_table,'车辆清单')
        self.vehicle_table.cellClicked.connect(lambda row,col:self.locate_replay_vehicle(self.vehicle_table.item(row,0).text()))
        event_page=QWidget();event_layout=QVBoxLayout(event_page);event_layout.setContentsMargins(5,5,5,5)
        event_top=QHBoxLayout();self.wait_filter=QLineEdit();self.wait_filter.setPlaceholderText('筛选车辆、类型或地点')
        event_top.addWidget(self.wait_filter,1);self.wait_count=QLabel();event_top.addWidget(self.wait_count);event_layout.addLayout(event_top)
        self.wait_model=WaitTableModel(event_page)
        self.wait_table=QTableView();self.wait_table.setModel(self.wait_model);self.wait_table.setAlternatingRowColors(True)
        self.wait_table.setStyleSheet('QTableView::item:selected{background:#dbeaf9;color:#173e64}')
        self.wait_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.wait_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.wait_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.wait_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.wait_table.verticalHeader().hide();event_layout.addWidget(self.wait_table)
        self.replay_lists.addTab(event_page,'等待事件')
        self.wait_filter.textChanged.connect(self.wait_model.filter)
        self.wait_model.modelReset.connect(self.update_wait_count)
        self.wait_table.clicked.connect(self.jump_to_wait_event)
        self.replay_views.currentChanged.connect(self.change_replay_view)
        self.replay_map.frameChanged.connect(self.update_fleet_summary)
        self.replay_3d.frameChanged.connect(self.update_fleet_summary)
        self.traffic_summary=QLabel();self.traffic_summary.setWordWrap(True);layout.addWidget(self.traffic_summary);self.traffic_summary.hide()
        self.audit_summary=QLabel('运行完成后载入压缩执行记录。回放按已执行事件重建，独立审计检查SOC、资源、库存与返场。');self.audit_summary.setWordWrap(True);layout.addWidget(self.audit_summary)
        self.tabs.addTab(panel,'执行回放')
        self.update_fleet_summary();self.update_wait_count()

    def update_wait_count(self):
        self.wait_count.setText(f'{self.wait_model.rowCount():,} 条 · 点击定位')

    def show_bottlenecks(self):
        if not self.replay or self.replay_mode.currentIndex()!=0:
            raise ValueError('请先选择一条已有运行回放。')
        from operations_insights import BottleneckDialog
        if getattr(self,'bottleneck_dialog',None):self.bottleneck_dialog.deleteLater()
        self.bottleneck_dialog=BottleneckDialog(self,table,fill)
        self.bottleneck_dialog.show()
        return self.bottleneck_dialog

    def update_fleet_summary(self,*_):
        in_frame=(self.replay_3d.vehicles_in_frame() if self.replay_views.currentIndex()==0
                  else self.replay_map.vehicles_in_frame()) if self.replay_total else 0
        self.fleet_summary.setText(f'本次总车辆数 {self.replay_total:,}　 ·　 画面内 {in_frame:,}　 ·　 已返场 {self.replay_returned:,}')

    def change_replay_view(self,index):
        comparing=index==self.history_tab
        self.fleet_summary.setVisible(not comparing)
        self.replay_lists.setVisible(not comparing and getattr(self,'focus_3d_state',None) is None)
        self.sync_replay_range()
        if comparing:
            self.history_compare.render_frame(self.replay_time_s,self.replay_vehicle_rows)
        else:self.update_fleet_summary()

    def fit_replay(self):
        if self.replay_views.currentIndex()==0:self.replay_3d.camera('overview')
        elif self.replay_views.currentIndex()==self.history_tab:self.history_compare.map.fit()
        else:self.replay_map.fit()

    def locate_replay_vehicle(self,tid):
        self.replay_3d.scene.selectVehicle(tid)
        self.replay_map.highlight_truck(tid)
        if self.replay_views.currentIndex()==0:
            self.replay_3d.camera('follow')
        else:
            self.replay_map.locate_truck(tid)
        for row in range(self.vehicle_table.rowCount()):
            item=self.vehicle_table.item(row,0)
            if item.text()==tid:
                self.vehicle_table.selectRow(row);self.vehicle_table.scrollToItem(item);break

    def jump_to_wait_event(self,index):
        if not self.replay or self.replay_mode.currentIndex()!=0:return
        event=self.wait_model.rows[index.row()]
        self.seek_replay_time(event.seek_time)
        self.locate_replay_vehicle(event.vehicle)

    def replay_bounds(self):
        if self.replay_views.currentIndex()==self.history_tab:
            bounds=self.history_compare.play_limits()
            if bounds:return bounds
        return 0.,self.replay_end_s

    def sync_replay_range(self):
        if not self.replay or self.replay_mode.currentIndex()!=0:return
        lower,upper=self.replay_bounds()
        self.slider.blockSignals(True)
        self.slider.setRange(math.floor(lower/6),max(math.floor(lower/6)+1,math.ceil(upper/6)))
        self.slider.blockSignals(False)
        self.seek_replay_time(self.replay_time_s)

    def seek_replay_time(self,seconds):
        lower,upper=self.replay_bounds()
        seconds=min(upper,max(lower,seconds))
        self.play_timer.stop();self.play_button.setText('播放')
        value=self.slider.minimum() if seconds==lower else self.slider.maximum() if seconds==upper else round(seconds/6)
        self.slider.blockSignals(True);self.slider.setValue(value);self.slider.blockSignals(False)
        self.render_replay_at(seconds)

    def switch_replay_mode(self,index):
        if not self.project:return
        self.play_timer.stop();self.play_button.setText('播放')
        if index==1:self.display_current_mine()
        elif self.result:self.load_replay()

    def display_current_mine(self):
        if not self.project:return
        mine=read(self.project.model_dir()/'mine.json');self.replay_map.load(mine);self.replay_3d.load(mine);self.replay_3d.scene.set_resources(self.project.meta.get('scenario',{}));self.traffic_summary.hide()
        self.clear_replay_lists();self.play_button.setEnabled(False);self.speed.setEnabled(False);self.slider.setEnabled(False);self.replay_clock.setText('地图预览')
        self.audit_summary.setText(f'当前地图 r{self.project.current_revision:04d} 预览。未叠加历史车辆或运量。历史运行仍使用运行时地图，可切换“历史运行回放”查看。')

    def toggle_3d_focus(self):
        if getattr(self,'focus_3d_state',None) is None:
            self.focus_3d_state=[(d,d.isVisible()) for d in self.findChildren(QDockWidget)]
            for d,visible in self.focus_3d_state:d.hide()
            self.replay_lists.hide();self.replay_3d.expand.setText('恢复布局')
        else:
            for d,visible in self.focus_3d_state:d.setVisible(visible)
            self.focus_3d_state=None;self.replay_lists.show();self.replay_3d.expand.setText('展开三维')

    def refresh_enabled(self):
        busy=self.process is not None
        for key in ['new','open']:self.actions[key].setEnabled(not busy)
        for key in ['save','run']:self.actions[key].setEnabled(self.project is not None and not busy)
        archive_view=self.rerun_replay and self.tabs.currentIndex()==3
        for key in ['audit','export']:self.actions[key].setEnabled(self.result is not None and not busy and not archive_view)
        self.actions['cancel'].setEnabled(busy)
        self.detailed_cost_button.setEnabled(self.result is not None and not busy and not archive_view)
        if hasattr(self,'editor'):self.editor.setEnabled(self.project is not None and not busy)
        if hasattr(self,'product'):
            self.tabs.widget(1).setEnabled(self.project is not None and not busy)
            self.product.start_button.setEnabled(self.project is not None and not busy and not self.product.running)
            self.product.resume_button.setEnabled(self.project is not None and not busy and not self.product.running)
            self.product.stop_button.setEnabled(self.product.running or self.product.current_row is not None)
        self.tyre_group.setEnabled(not busy)

    def new_project(self):
        if self.process:raise ValueError('请先等待或取消当前任务')
        d=NewProjectDialog(self)
        if d.exec()==QDialog.DialogCode.Accepted:
            p=Project.create(d.folder.text(),d.name.text(),d.case.currentData());self.open_project(p.file)

    def choose_project(self):
        if self.process:raise ValueError('请先等待或取消当前任务')
        file,_=QFileDialog.getOpenFileName(self,'打开矿场项目',str(DEFAULT_PROJECTS),'矿场项目 (project.json)')
        if file:self.open_project(Path(file))

    def open_project(self,file):
        if self.process:raise ValueError('当前任务尚未结束')
        file=Path(file).resolve()
        if self.project and file==self.project.file:return
        new_lock=QLockFile(str(file.parent/'.desktop.lock'));new_lock.setStaleLockTime(0)
        if not new_lock.tryLock(0):raise ValueError('该项目正在另一个桌面窗口中使用，请先关闭该窗口')
        try:new_project=Project(file)
        except Exception:
            new_lock.unlock();raise
        if self.project_lock:self.project_lock.unlock()
        self.project_lock=new_lock;self.project=new_project;p=self.project
        self.reload_model()
        self.setWindowTitle(p.meta['name']+f' — 矿山运营决策工作台 V{APP_VERSION}');self.project_title.setText(CASE_NAMES[p.meta['case']]+'模板 · 矿场地图与路线需求')
        self.route_panel.reset();self.map.load(self.mine);self.replay_map.load(self.mine);self.replay_3d.load(self.mine);self.replay_3d.scene.set_resources(p.meta.get('scenario',{}));self.update_tree()
        for combo in [self.from_id,self.to_id]:
            combo.clear()
            for f in self.mine['facilities']:combo.addItem(f['label']+' / '+f['id'],f['id'])
        self.to_id.setCurrentIndex(min(19,self.to_id.count()-1))
        for key,c in self.inputs.items():c.setValue(p.meta['scenario'][key])
        self._pre_eta_resources=None
        for key,c in self.traffic_controls.items():c.setValue(p.meta.get('research_scenario',{}).get(key,{'truck_count':100,'shift_min':1260,'seed':17}[key]))
        config=p.meta.get('research_scenario',{})
        self.incident_plan=p.meta.get('custom_incidents',config.get('incidents',[]))
        self.update_incident_status()
        self.preset.setCurrentIndex(max(0,self.preset.findData(config.get('preset','ss_ambc'))))
        self.change_preset()
        self.traffic_arm.setCurrentIndex(max(0,self.traffic_arm.findData(config.get('arm','platoon'))))
        for key,c in self.costs.items():c.setText(str(p.meta.get('costs',{}).get(key,'')))
        for key,c in self.targets.items():c.setText(str(p.meta.get('targets',{}).get(key,'')))
        self.bundle_fee.setChecked(p.meta.get('costs',{}).get('swap_fee_includes_energy',False))
        chosen=read(ASSETS/f'{p.meta["case"]}_policy.json')['candidate']
        self.policy_info.setPlainText('最终方法：SS-AMBC\n工况：'+CASE_NAMES[p.meta['case']]+'\n冻结配置：'+chosen['id']+'\n有限前瞻循环：'+str(chosen['method']['preview_cycles'])+'\n常态联合波动：joint-routine.v1\n计算版本：'+p.meta['bundle_id'][:16]+'\n运输预留21.5808%，到站/执行返场预留19%。')
        self.status.setText(str(p.root));self.log.appendPlainText('打开项目：'+str(p.file));self.refresh_results();self.product.campaign=None;self.product.project_changed();self.refresh_enabled();self.tabs.setCurrentIndex(5)

    def reload_model(self):
        p=self.project;self.mine=read(p.model_dir()/'mine.json')
        self.query_lookup={r['segment_id']:r for r in read(p.model_dir()/'query_joint_shrinkage_100.json')['rows'] if r['truck_type']=='dn145' and r['direction']=='ab' and r['payload_state']=='loaded'}
        self.route_panel.reset();self.map.load(self.mine)
        for combo in [self.from_id,self.to_id]:
            current=combo.currentData();combo.clear()
            for f in self.mine['facilities']:combo.addItem(f['label']+' / '+f['id'],f['id'])
            if combo.findData(current)>=0:combo.setCurrentIndex(combo.findData(current))
        self.inputs['shovel_count'].setMaximum(sum(f['type'] in {'coal_shovel','overburden_shovel'} for f in self.mine['facilities']))
        self.inputs['station_count'].setMaximum(sum(f['type']=='swap_station' for f in self.mine['facilities']))
        self.update_tree();self.editor.refresh()
        if hasattr(self,'product') and self.product.shovel_list.count():self.product.project_changed()

    def save_scenario(self):
        if not self.project:raise ValueError('请先打开项目')
        if self.process:raise ValueError('计算期间不能修改当前方案，请等待任务结束')
        from core import validate_scenario
        scenario=self.product.scenario();validate_scenario(scenario)
        self.project.meta['scenario']=scenario;self.project.save();self.product.refresh_home();self.log.appendPlainText('运营方案已保存。')

    def query_route(self):
        if not self.project:raise ValueError('请先打开项目')
        if self.process:raise ValueError('请等待当前查询完成')
        self.last_payload=self.load.currentData()
        self.submit('route',{'from_id':self.from_id.currentData(),'to_id':self.to_id.currentData(),'payload_state':self.load.currentData()})

    def run_scenario(self):
        from operations import preflight
        if not self.project:raise ValueError('请先打开项目')
        report=preflight(self.project,self.product.scenario())
        if not report['passed']:raise ValueError('\n'.join(i['message'] for i in report['issues'] if i['level']=='error'))
        self.save_scenario();self.submit('run',{'scenario':self.project.meta['scenario']})

    def submit(self,kind,payload):
        if self.process:raise ValueError('已有计算任务正在执行')
        self.job=self.project.new_job(kind,payload);self.job_path=self.project.root/'jobs'/f'{self.job["id"]}.json'
        self.cancel_requested=False
        self.process=QProcess(self);self.process.setWorkingDirectory(str(self.project.root));self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env=QProcessEnvironment.systemEnvironment();env.insert('PYTHONUTF8','1');env.insert('PYTHONIOENCODING','utf-8');self.process.setProcessEnvironment(env)
        self.worker_log_buffer=WorkerLogBuffer()
        if getattr(sys,'frozen',False):args=['--worker',str(self.job_path)]
        else:args=[str(BASE/'main.py'),'--worker',str(self.job_path)]
        self.process.readyReadStandardOutput.connect(self.read_output);self.process.finished.connect(self.job_finished)
        self.process.errorOccurred.connect(self.process_error);self.process.start(sys.executable,args)
        self.poller.start();self.progress.setValue(0);self.status.setText('计算任务：'+kind);self.log.appendPlainText('提交任务 '+kind+' / '+self.job['id'][:8]);self.refresh_enabled()

    def read_output(self):
        if self.process:
            for line in self.worker_log_buffer.feed(bytes(self.process.readAllStandardOutput())):self.log.appendPlainText(line)

    def poll_job(self):
        if self.job:
            try:
                j=read(self.job_path);self.progress.setValue(int(j.get('progress',0)));self.status.setText(j.get('message','等待计算进程'))
            except (OSError,ValueError):pass

    def process_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            j=read(self.job_path);j.update(state='failed',message=self.process.errorString());write(self.job_path,j);self.job_finished(-1,QProcess.ExitStatus.CrashExit)

    def job_finished(self,code,exit_status):
        if not self.process:return
        self.read_output()
        for line in self.worker_log_buffer.feed(b'',final=True):self.log.appendPlainText(line)
        self.poller.stop();j=read(self.job_path);self.process.deleteLater();self.process=None
        if self.cancel_requested and j['state']!='succeeded':
            j.update(state='cancelled',message='用户取消，未完成运行不计入结果',updated=stamp());write(self.job_path,j)
        if j['state']=='succeeded':
            self.progress.setValue(100)
            if j['kind']=='route':
                r=read(self.project.root/j['output']);self.map.path(r['points']);self.route_summary.setText(f'距离 {r["distance_km"]:.3f} km　移动时间 {r["travel_time_min"]:.2f} min　SOC需求 {r["soc_delta_pct"]:.3f} 个百分点　800 kWh容量换算 {r["equivalent_energy_kwh_assumed"]:.2f} kWh')
                self.show_details(r);self.tabs.setCurrentIndex(0);self.guarded(lambda:self.route_panel.result(r))
            elif j['kind']=='run':
                self.project.meta=read(self.project.file)
                if self.product.current_row is None:self.refresh_results();self.tabs.setCurrentIndex(2)
            elif j['kind']=='traffic_run':
                self.refresh_results();self.tabs.setCurrentIndex(2)
                opened=read(self.project.root/j['output'])
                self.run_select.setCurrentIndex(next(i for i,r in enumerate(self.rows) if r['run_id']==opened['run_id']))
            elif j['kind']=='traffic_tyre':
                priced=read(self.project.root/j['output'])
                if self.result and priced['source_run']==self.result['run_id']:
                    self.tyre_valuation=priced;self.display_tyres()
            elif j['kind'] in {'audit','traffic_audit'}:
                a=read(self.project.root/j['output']);self.audit_summary.setText('重新独立审计：'+('通过' if a['audit']['passed'] else '未通过')+'；与保存结果'+('一致' if a['matches_saved'] else '不同'))
                self.show_details(a);self.tabs.setCurrentIndex(3)
            elif j['kind']=='data_import':
                self.product.show_dataset(read(self.project.root/j['output']));self.tabs.setCurrentIndex(7)
            elif j['kind'] in {'map_check','map_publish'}:
                output=read(self.project.root/j['output'])
                if j['kind']=='map_publish':
                    self.project.meta=read(self.project.file);self.reload_model();self.editor.show_report(output['report'])
                    self.route_summary.setText(f'已切换到矿场版本 r{self.project.current_revision:04d}，请重新查询路线。历史运行仍使用各自版本。')
                else:self.editor.show_report(output)
                self.tabs.setCurrentIndex(4)
        elif j['state'] not in {'cancelled','failed'}:
            j.update(state='failed',message=f'计算进程异常退出，代码{code}');write(self.job_path,j)
        self.status.setText(j.get('message',j['state']));self.log.appendPlainText('任务状态：'+j['state']);self.job=None
        campaign_job=self.product.job_done(j);self.refresh_enabled();self.product.refresh_home()
        if j['state']=='failed' and not campaign_job:self.error(j.get('message','计算失败'))

    def cancel_job(self):
        if self.process:
            if hasattr(self,'product'):self.product.running=False
            self.cancel_requested=True
            self.process.kill();self.log.appendPlainText('已取消当前任务，保留诊断及已完成运行。')

    def refresh_results(self):
        self.rows=self.project.results();self.run_select.blockSignals(True);self.run_select.clear()
        for r in self.rows:self.run_select.addItem(f'{r.get("display_method","SS-AMBC")} / {r["created"][:19]} / {r["parameters"]["truck_count"]}车 / {r["parameters"]["shift_min"]:g} min / {r["kpi"]["total_tons"]:,.0f} t')
        self.run_select.blockSignals(False);self.select_result(0 if self.rows else -1)

    def open_saved_replay(self,file,run_id,digest):
        if self.process:
            raise ValueError('请等待当前计算结束，再打开归档回放。')
        if file!=self.project.file:
            self.open_project(file)
        index=next((i for i,row in enumerate(self.rows) if row['run_id']==run_id and row['replay_sha256']==digest),-1)
        if index<0:
            raise ValueError('项目中找不到匹配的回放记录，请刷新归档矩阵。')
        self.replay_mode.blockSignals(True)
        self.replay_mode.setCurrentIndex(0)
        self.replay_mode.blockSignals(False)
        if self.replay_views.currentIndex()==self.history_tab:
            self.replay_views.setCurrentIndex(0)
        self.run_select.blockSignals(True)
        self.run_select.setCurrentIndex(index)
        self.run_select.blockSignals(False)
        self.select_result(index)
        self.tabs.setCurrentIndex(3)
        self.seek_replay_time(0)

    def open_rerun_replay(self,archive):
        if self.process:raise ValueError('请等待当前计算结束，再打开归档回放。')
        archive.verify()
        with gzip.open(archive.file,'rt',encoding='utf8') as handle:data=json.load(handle)
        if archive.study_map_digest and data['source_sha256']['mine.json']!=archive.study_map_digest:
            raise ValueError('执行日志对应的矿场版本与归档不符')
        mine=read(archive.mine)
        self.replay_mode.blockSignals(True)
        self.replay_mode.setCurrentIndex(0)
        self.replay_mode.blockSignals(False)
        self.replay_views.setCurrentIndex(0)
        old=self.rerun_replay
        self.rerun_replay=archive
        try:
            self.load_replay_data(data,mine,archive.result)
        except Exception:
            self.rerun_replay=old
            raise
        self.replay_mode.setEnabled(False)
        self.replay_views.setTabEnabled(self.history_tab,False)
        self.close_rerun_button.show()
        self.tabs.setCurrentIndex(3)
        self.seek_replay_time(0)
        self.refresh_enabled()

    def close_rerun_replay(self):
        if not self.rerun_replay:return
        self.select_result(self.run_select.currentIndex())
        if not self.result:self.replay_mode.setCurrentIndex(1)

    def select_result(self,index):
        self.rerun_replay=None
        self.replay_mode.setEnabled(True);self.close_rerun_button.hide()
        self.result=self.rows[index] if 0<=index<len(self.rows) else None;self.valuation=None;self.tyre_valuation=None;self.replay=None;self.traffic_replay=None;self.play_timer.stop();self.play_button.setText('播放');self.traffic_summary.hide()
        research=bool(self.result and self.result.get('engine')==VERSION)
        self.tyre_group.setVisible(research);self.tyre_summary.setVisible(research)
        if self.result:
            r=self.result; metrics=list(METRICS)
            if r['kpi'].get('shovels_repositioned') is not None:
                metrics.extend([('shovels_repositioned','发生微移的电铲数'),('shovel_moves','电铲移位次数'),
                    ('shovel_reposition_min','电铲移位合计 铲·min'),('shovel_reposition_max_m','单铲最大班内移位 m')])
            if research:metrics.extend([('traffic_wait_truck_min','道路通行等待 车·min'),('passing_slowdown_truck_min','会车限速增加的行驶时间 车·min'),('planned_launch_wait_truck_min','计划发车等待 车·min'),('returned','已返场车辆')])
            if research:metrics.extend([('incident_configured','已配置的故障事件'),('incident_realized','实际发生的故障事件')])
            if research:metrics.extend([('total_wait_truck_min','总等待（含发车与批次等待）车·min'),
                                        ('min_home_soc','最低返场 SOC %'),('eta_slot_diversions','到铲时隙新增改派')])
            fill(self.result_table,[(label,number(r['kpi'].get(key))) for key,label in metrics if not research or key in r['kpi']])
            scope={'mixed':'煤剥混合','spoil':'全剥离','coal':'采煤'}.get(r.get('material_scope',r['case']),r['case'])
            from vehicle_load import label
            load_basis='' if research else '\n'+label(r.get('operating_scenario',{}))
            self.result_status.setText(r.get('display_method','SS-AMBC')+' / '+scope+'　独立审计：'+('通过' if r['audit']['passed'] else '未通过')+f'　矿场 r{r.get("mine_revision",0):04d}'+'\n'+r.get('study_source','运行结果')+' · '+r['run_id'][:16]+load_basis)
            evals=sorted((self.project.root/'evaluations').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)
            self.valuation=next((v for p in evals if (v:=read(p))['run_id']==r['run_id']),None)
            if self.replay_mode.currentIndex()==1:self.display_current_mine()
            else:self.load_replay()
            self.display_cost()
            if research:
                tyres=sorted((self.project.root/'tyre_evaluations').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)
                self.tyre_valuation=next((v for p in tyres if (v:=read(p))['source_run']==r['run_id']),None)
                if self.tyre_valuation:
                    params=self.tyre_valuation['pricing']
                    self.tyre_share.setCurrentIndex(self.tyre_share.findData(params['share']))
                    for key,c in self.tyre_controls.items():c.setValue(params[key])
                self.display_tyres()
        else:
            fill(self.result_table,[]);self.result_status.setText('暂无完成运行');self.cost_summary.setText('运行后可输入费用并重算。')
            self.clear_replay_lists();self.replay_map.load(self.mine);self.replay_3d.load(self.mine);self.replay_3d.scene.set_resources(self.project.meta.get('scenario',{}))
        self.refresh_enabled()

        if hasattr(self,'product') and self.tabs.currentIndex()==self.product.home_index:
            self.product.refresh_home()

    def reprice(self):
        if not self.result:raise ValueError('请先选择已完成的仿真运行')
        params={key:float(c.text()) for key,c in self.costs.items() if c.text().strip()}
        params['swap_fee_includes_energy']=self.bundle_fee.isChecked()
        targets={key:float(c.text()) for key,c in self.targets.items() if c.text().strip()}
        if any(not math.isfinite(v) or v<=0 for v in targets.values()):raise ValueError('运输目标必须为正有限数')
        self.valuation=evaluate(self.result,params,targets);write(self.project.root/'evaluations'/f'{self.valuation["id"]}.json',self.valuation)
        self.project.meta['costs']=params;self.project.meta['targets']=targets;self.project.save();self.display_cost();self.log.appendPlainText('费用重算已保存，生产结果和回放未改变。')

    def display_cost(self):
        if self.valuation:
            v=self.valuation;self.cost_summary.setText('已计总费用：'+number(v['total'])+'\n已计单位费用：'+number(v['unit_cost'],4)+' / t\n'+('满足已设置目标和审计条件' if v['eligible'] else '暂不形成经济推荐')+'\n未计入：'+'、'.join(COST_NAMES.get(k,k) for k in v['omitted']))
        else:self.cost_summary.setText('未提供费用评价。填写的项目之外不按免费解释。')

    def audit_result(self):
        if not self.result:raise ValueError('请先选择完成运行')
        kind='traffic_audit' if self.result.get('engine')==VERSION else 'audit'
        self.submit(kind,{'result_file':f'runs/{self.result["run_id"]}/result.json','mine_revision':self.result.get('mine_revision',0)})

    def price_tyres(self):
        if not self.result or self.result.get('engine')!=VERSION:raise ValueError('请先选择交通研究结果')
        pricing=tyre_policy(dict(share=self.tyre_share.currentData(),**{key:c.value() for key,c in self.tyre_controls.items()}))
        self.submit('traffic_tyre',{'result_file':f'runs/{self.result["run_id"]}/result.json',
                                    'mine_revision':self.result.get('mine_revision',0),'pricing':pricing})

    def display_tyres(self):
        if self.tyre_valuation:
            cost=self.tyre_valuation['cost'];self.tyre_summary.setText('前轴 '+number(cost['front'],2)+' · 后轴 '+number(cost['rear'],2)+' · 合计 '+number(cost['total'],2)+' · 每吨 '+number(cost['per_ton'],3)+'。按完成路段估算，单列于运营费用。')
        else:self.tyre_summary.setText('根据已执行路段、轴组载荷和坡度估算费用。参数为情景假设，计算无需重跑仿真。')

    def load_replay(self):
        if not self.result:return
        import hashlib
        file=self.project.path(self.result['replay_file'])
        if hashlib.sha256(file.read_bytes()).hexdigest()!=self.result['replay_sha256']:raise ValueError('回放文件校验失败')
        with gzip.open(file,'rt',encoding='utf8') as f:data=json.load(f)
        replay_mine=read(self.project.model_dir(self.result.get('mine_revision',0))/'mine.json')
        self.load_replay_data(data,replay_mine,self.result)

    def load_replay_data(self,data,replay_mine,result):
        self.play_button.setEnabled(True);self.speed.setEnabled(True);self.slider.setEnabled(True)
        audit='通过' if result['audit']['passed'] else '未通过'
        archive_info=(f'工作台重跑归档 · {result["display_method"]} · 种子 {result["parameters"]["seed"]}'
                      f' · 已保存审计：{audit}。') if self.rerun_replay else ''
        self.review_toggle.setChecked(False)
        self.review_toggle.setEnabled(True)
        self.review_data=data
        from route_lens import prefs
        import hashlib
        self.review_key=str(result.get('replay_sha256') or result.get('run_id') or hashlib.sha256(str(result).encode()).hexdigest())+'_'+str(result.get('mine_revision',0))
        self.review_saved.setText('书签 ('+str(len(prefs(self).get('marks',{}).get(self.review_key,[])))+')')
        if result.get('engine')==VERSION:
            self.work_review.load((r['start_s'],r['end_s'],r['kind'],r['vehicle'],r['resource']) for r in data['services'])
            from traffic_replay import TrafficReplay
            self.traffic_replay=TrafficReplay(data,replay_mine);self.replay={'research':True}
            self.replay_map.load(replay_mine);self.replay_3d.load(replay_mine);self.replay_3d.scene.set_resources(result['parameters'])
            self.traffic_summary.show();self.start_replay(data['shift_min'],self.traffic_replay.wait_events())
            self.audit_summary.setText(archive_info or result['study_source']+' · 保存审计：'+audit+'。回放使用执行日志，SOC取最近一条已记录事件。')
            return
        self.traffic_replay=None;self.traffic_summary.hide()
        log=data.get('log',data)
        for row in log.get('trace_segments',[]):
            if 'path_catalog_ref' in row:row.update(data['catalog'][row['path_catalog_ref']])
        self.work_review.load((r['start']*60,r['end']*60,r['state'],r['truck_id'],r.get('to')) for r in log['trace_segments'])
        self.replay=log;self.by_truck={}
        for row in log['trace_segments']:self.by_truck.setdefault(str(row['truck_id']),[]).append(row)
        self.return_times={str(e['truck_id']):e['time'] for e in log.get('return_events',[])}
        for tid,truck in log.get('final_trucks',{}).items():
            if truck['state']=='parked' and truck['location_id']==log['initial_trucks'][tid].get('home_parking_id',log['initial_trucks'][tid]['location_id']):
                self.return_times.setdefault(tid,log['shift_min'])
        self.starts={}
        for tid,traces in self.by_truck.items():
            traces.sort(key=lambda t:(t['start'],t['end']));soc=log['initial_trucks'][tid]['soc_pct']
            for trace in traces:
                trace['_soc_start']=soc
                if trace['state']=='swapping':soc=100.
                else:soc-=trace.get('realized_soc_delta_pct',0) or 0
            self.starts[tid]=[tr['start'] for tr in traces]
        self.replay_map.load(replay_mine);self.replay_3d.load(replay_mine);self.replay_3d.scene.set_resources(log.get('scenario',{}));self.start_replay(log['shift_min'],legacy_wait_events(log))
        self.audit_summary.setText(archive_info or '保存审计：'+audit+'。可点击“独立审计”重新核查同一执行记录。')

    def clear_replay_lists(self):
        self.review_toggle.setChecked(False);self.review_toggle.setEnabled(False)
        self.bottleneck_button.setEnabled(False)
        self.vehicle_table.setRowCount(0);self.wait_model.set_events([])
        if self.replay_views.currentIndex()==self.history_tab:self.replay_views.setCurrentIndex(0)
        self.replay_views.setTabEnabled(self.history_tab,False);self.replay_vehicle_rows={}
        self.replay_total=0;self.replay_returned=0;self.update_fleet_summary()

    def start_replay(self,shift_min,events):
        self.bottleneck_button.setEnabled(True)
        self.vehicle_table.setRowCount(0)
        self.wait_filter.clear();self.wait_model.set_events(events)
        self.slider.blockSignals(True)
        self.slider.setRange(0,round(shift_min*10));self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.replay_end_s=shift_min*60
        self.replay_time_s=0.
        self.replay_vehicle_rows={}
        self.history_compare.attach(self.replay_map.mine)
        self.replay_views.setTabEnabled(self.history_tab,True)
        self.sync_replay_range()

    def toggle_play(self):
        if not self.replay or self.replay_mode.currentIndex()==1:return
        if self.play_timer.isActive():self.play_timer.stop();self.play_button.setText('播放')
        else:
            lower,upper=self.replay_bounds()
            if self.replay_time_s>=upper:self.seek_replay_time(lower)
            self.play_head=self.replay_time_s/6;self.play_last=time.monotonic();self.play_timer.start();self.play_button.setText('暂停')

    def seek_playback(self,value):
        self.play_head=self.slider_time(value)/6;self.play_last=time.monotonic()

    def advance_replay(self):
        now=time.monotonic();elapsed=now-self.play_last;self.play_last=now
        lower,upper=self.replay_bounds()
        self.play_head=min(upper/6,self.play_head+elapsed*self.speed.currentData()/6)
        clip=self.work_review.clip()
        if clip and self.work_review.loop.isChecked() and not clip[0]<=self.play_head*6<clip[1]:
            self.play_head=clip[0]/6
        done=self.play_head>=upper/6
        value=self.slider.maximum() if done else int(self.play_head)
        if done or value!=int(self.replay_time_s/6) or self.replay_views.currentIndex()==0:
            self.slider.blockSignals(True);self.slider.setValue(value);self.slider.blockSignals(False)
            self.render_replay_at(upper if done else max(lower,self.play_head*6))
        if done:self.play_timer.stop();self.play_button.setText('播放')

    def slider_time(self,value):
        lower,upper=self.replay_bounds()
        if value==self.slider.minimum():return lower
        if value==self.slider.maximum():return upper
        return max(lower,min(upper,value*6))

    def render_replay(self):
        if self.replay:self.render_replay_at(self.slider_time(self.slider.value()))

    def render_replay_at(self,time_s):
        if not self.replay or self.replay_mode.currentIndex()==1:return
        self.replay_time_s=time_s
        if self.work_review.isVisible() and not self.work_review.loop.isChecked():
            e=self.work_review.clip()
            if not e or not e[0]<=time_s<e[1]:self.work_review.sync()
        now=time_s/60;self.replay_clock.setText(replay_clock(time_s));vehicles=[];facilities={f['id']:f for f in self.replay_map.mine['facilities']}
        shovel_positions=self.replay_3d.scene.update_shovels(now)
        self.replay_map.move_shovels(shovel_positions)
        if shovel_positions:
            from mine_editor import lonlat
        if self.traffic_replay:
            vehicles,blocks,stations=self.traffic_replay.snapshot(time_s)
            incidents=self.traffic_replay.incident_markers(time_s)
            self.replay_map.set_incidents(incidents)
            self.replay_3d.scene.set_traffic(blocks,stations,time_s,incidents=incidents,
                                             passing=self.traffic_replay.passing_markers)
            self.show_replay_fleet(vehicles)
            names=sorted(blocks,key=lambda k:blocks[k]['queue_ab']+blocks[k]['queue_ba'],reverse=True)[:3]
            congested=[f'{k}（AB {blocks[k]["queue_ab"]} / BA {blocks[k]["queue_ba"]}）' for k in names if blocks[k]['queue_ab']+blocks[k]['queue_ba']]
            counts={key:sum(v['trafficKind']==key for v in vehicles)
                    for key in ('passing','single_wait','junction_wait','downstream_wait','headway_wait','incident_wait')}
            labels=[('passing','会车区行驶'),('single_wait','单车道等待'),('junction_wait','路口等待'),
                    ('downstream_wait','下游堵塞'),('headway_wait','跟车等待'),('incident_wait','故障等待')]
            active='　'.join(f'{label} {counts[key]}' for key,label in labels if counts[key])
            detail='　|　单车道入口：'+'、'.join(congested) if congested else ''
            faults='　|　'+ '、'.join(f'{z["label"]}（剩 {z["remaining_min"]:.0f} min）' for z in incidents) if incidents else ''
            offline={z['target'] for z in incidents if z['kind']=='swap_out'}
            available=sum(s['full']>0 and fid not in offline for fid,s in stations.items())
            self.traffic_summary.setText(f'可服务且有满电库存的换电站 {available}/{len(stations)}'+('　|　'+active if active else '')+detail+faults)
            return
        outages=self.replay.get('shared_facility_incidents',())
        if outages:
            incidents=[]
            for event in outages:
                if event['start']<=now<event['end']:
                    fid=event['resource']
                    kind='swap_out' if event['name']=='swap_station_outage' else 'crusher_out'
                    incidents.append(dict(target=fid,point=facilities[fid]['lonlat'],kind=kind,
                                          label=INCIDENT_LABELS[kind]+' · '+fid,remaining_min=event['end']-now))
            self.replay_map.set_incidents(incidents)
            self.replay_3d.scene.set_traffic({}, {},time_s,incidents=incidents)
        for tid,initial in self.replay['initial_trucks'].items():
            traces=self.by_truck.get(str(tid),[]);i=bisect_right(self.starts.get(str(tid),[]),now)-1
            tr=None;heading=0
            if i<0:point=facilities[initial['location_id']]['lonlat'];state='待派';soc=initial['soc_pct'];location=initial['location_id'];task='等待任务'
            else:
                tr=traces[i];fraction=max(0,min(1,(now-tr['start'])/max(1e-9,tr['end']-tr['start'])))
                pts=tr.get('points',[]);state=tr['state'];location=tr.get('to','');task=str(tr.get('from',''))+' → '+str(tr.get('to',''))
                if pts:
                    lens=[math.hypot((b[0]-a[0])*math.cos(math.radians(a[1])),b[1]-a[1]) for a,b in zip(pts,pts[1:])];target=sum(lens)*fraction;point=pts[-1]
                    for a,b,length in zip(pts,pts[1:],lens):
                        if target<=length and length>0:
                            r=target/length;point=[a[0]+r*(b[0]-a[0]),a[1]+r*(b[1]-a[1])];heading=math.degrees(math.atan2((b[0]-a[0])*math.cos(math.radians(a[1])),-(b[1]-a[1])));break
                        target-=length
                else:point=facilities.get(tr.get('from'),facilities[initial['location_id']])['lonlat']
                if state=='loading' and location in shovel_positions and now<tr['end']:
                    point=lonlat(shovel_positions[location],self.replay_map.mine['metadata'])
                soc=tr['_soc_start']-fraction*(tr.get('realized_soc_delta_pct',0) or 0)
                if state=='swapping' and fraction>=1:soc=100.
                if now>=tr['end']:
                    state='已返场' if tr['state']=='returning' else '待下一事件'
            returned=self.return_times.get(tid,math.inf)<=now
            if returned:state='parked'
            vehicles.append(dict(id=str(tid),point=point,heading=heading,soc=soc,state=state,stateLabel=STATE_NAMES.get(state,state),task=task,location=location,
                                 loaded=bool(tr and tr['state'] in {'loaded_haul','unloading','queue_dump','dumping','queue_unload'}),
                                 phase=fraction if tr else 0.,clockSec=time_s,material=(tr or {}).get('material',''),returned=returned,_trace=tr))
        self.show_replay_fleet(vehicles)

    def show_replay_fleet(self,vehicles):
        self.replay_total=len(vehicles);self.replay_returned=sum(v['returned'] for v in vehicles)
        self.replay_vehicle_rows={v['id']:v for v in vehicles}
        self.replay_3d.update_vehicles(vehicles)
        self.vehicle_table.setRowCount(len(vehicles))
        clock=self.replay_clock.text()
        for row,v in enumerate(vehicles):
            self.replay_map.truck(v['id'],v['point'],v['state'],v.get('trafficKind',''),v['stateLabel'])
            for column,value in enumerate((v['id'],clock,v['stateLabel'],f'{v["soc"]:.2f}',v['location'])):
                item=self.vehicle_table.item(row,column)
                if item is None:self.vehicle_table.setItem(row,column,QTableWidgetItem(str(value)))
                elif item.text()!=str(value):item.setText(str(value))
        self.update_fleet_summary()
        if self.replay_views.currentIndex()==self.history_tab:
            self.history_compare.render_frame(self.replay_time_s,self.replay_vehicle_rows)

    def export_result(self):
        if not self.result:raise ValueError('请先选择完成运行')
        folder=QFileDialog.getExistingDirectory(self,'选择报告输出目录',str(self.project.root/'reports'))
        if folder:
            self.export_to(folder)

    def export_to(self,folder):
        if not self.result:raise ValueError('请先选择完成运行')
        page,base=export_files(self.project,self.result,self.valuation,folder,tyres=self.tyre_valuation)
        doc=QTextDocument();doc.setHtml(page);writer=QPdfWriter(str(base.with_suffix('.pdf')));writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4));writer.setResolution(150);doc.print_(writer)
        self.log.appendPlainText('已导出PDF、HTML、CSV和JSON：'+str(base));self.status.setText('报告已导出至 '+str(folder))
        return base

    def closeEvent(self,event):
        if self.process:
            answer=QMessageBox.question(self,'计算尚未结束','关闭将取消当前任务，保留已完成运行。是否关闭？')
            if answer!=QMessageBox.StandardButton.Yes:event.ignore();return
            process=self.process;self.cancel_job();process.waitForFinished(3000)
        self.play_timer.stop();event.accept()
        if self.project_lock:self.project_lock.unlock()
