"""Guided operating workflows, resource campaigns and project care."""
from pathlib import Path
import math
import time

from PySide6.QtCore import Qt,QTimer,QUrl
from PySide6.QtGui import QColor,QPainter,QPen,QFont,QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,
    QGroupBox,QLineEdit,QSpinBox,QComboBox,QCheckBox,QTableWidgetItem,QFileDialog,QInputDialog,
    QMessageBox,QScrollArea,QListWidget,QListWidgetItem,QSplitter,QFrame)
from core import read,write,stamp
from operations import (VERSION,RESOURCE_KEYS,preflight,save_plan,plans,compatible_plan,
    build_candidates,new_campaign,resolve_cached,computation_signatures,compare_campaign,export_comparison,
    backup_project,restore_backup,diagnostic_bundle,selected_facilities)

RESOURCE_NAMES=['矿车','电铲','换电站','每站电池名额']
STYLE='''
QMainWindow,QDialog {background:#f3f6fa;color:#20344d;}
QWidget {font-family:"Microsoft YaHei UI";font-size:10pt;}
QToolBar {background:#ffffff;border:0;border-bottom:1px solid #dde5ef;padding:7px;spacing:5px;}
QToolButton {border-radius:5px;padding:7px 10px;color:#315371;} QToolButton:hover{background:#e7f0fb;}
QMenuBar {background:white;padding:2px;} QMenu{background:white;padding:5px;}
QDockWidget {color:#536880;font-weight:600;}
QTreeWidget {background:#142c45;color:#d5e3ef;border:0;outline:none;}
QTreeWidget::item {padding:10px 7px;margin:1px 5px;border-radius:5px;}
QTreeWidget::item:selected {background:#24557b;color:#ffffff;}
QTreeWidget::item:hover {background:#203f5d;}
QTreeWidget::branch {background:#142c45;}
QPlainTextEdit,QTextEdit,QTableWidget,QListWidget {background:white;border:1px solid #dce5ee;border-radius:6px;alternate-background-color:#f5f8fc;}
QTableWidget {gridline-color:#edf1f5;selection-background-color:#dcecfb;selection-color:#173550;}
QHeaderView::section {background:#edf3fa;padding:9px;border:0;color:#425b74;font-weight:600;}
QGroupBox {background:white;border:1px solid #dce5ee;border-radius:8px;margin-top:16px;padding:15px;font-weight:600;}
QGroupBox::title {subcontrol-origin:margin;left:13px;padding:0 6px;color:#38536d;}
QTabWidget::pane {background:white;border:1px solid #dce5ee;}
QTabBar::tab {padding:9px 15px;background:#edf2f8;color:#5b7186;}
QTabBar::tab:selected {background:white;border-top:3px solid #187eaa;color:#146a92;}
QPushButton {background:#f1f6fc;border:1px solid #cad9e7;border-radius:6px;padding:8px 13px;color:#244b70;}
QPushButton:hover {background:#e0edf9;border-color:#84afce;}
QPushButton[primary="true"] {background:#167eaa;color:white;border-color:#167eaa;}
QPushButton[primary="true"]:hover {background:#116c94;}
QPushButton:disabled {background:#edf1f5;color:#9aabb9;border-color:#dfe6ec;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {background:white;border:1px solid #cbd9e5;border-radius:5px;padding:6px;min-height:19px;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus {border-color:#238ab5;}
QLabel[role="title"] {font-size:21pt;font-weight:600;color:#183d5b;}
QLabel[role="muted"] {color:#6b8195;}
QLabel[role="metric"] {font-size:23pt;font-weight:600;color:#0e789a;}
QFrame[role="card"] {background:white;border:1px solid #dce6ef;border-radius:9px;}
QFrame[role="hero"] {background:#153954;border:0;border-radius:10px;}
QFrame[role="hero"] QLabel {color:#edf7ff;}
QStatusBar {background:#e7eff7;color:#3e5d78;}
QProgressBar {border:1px solid #cbd9e6;border-radius:5px;background:#fff;text-align:center;}
QProgressBar::chunk {background:#1c93ae;border-radius:4px;}
QScrollArea {background:transparent;border:0;}
QScrollBar:vertical {width:10px;background:#f0f4f8;} QScrollBar::handle:vertical{background:#bacbd9;border-radius:4px;min-height:30px;}
'''


class ComparisonChart(QWidget):
    """A native summary chart. It displays measured saved results only."""
    def __init__(self):
        super().__init__();self.rows=[];self.setMinimumHeight(180)
    def set_rows(self,rows):self.rows=rows;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor('#f5f9fc'));p.setPen(QColor('#3a5670'))
        p.drawText(15,24,'候选方案平均运输量 / t  ·  蓝色采煤，青色剥离')
        rows=[r for r in self.rows if r['total_tons'] is not None][:12]
        if not rows:p.drawText(15,70,'完成计算后显示结果，不使用演示数值。');return
        maximum=max(r['total_tons'] for r in rows) or 1
        height=max(14,min(28,(self.height()-45)/len(rows)-6))
        for i,r in enumerate(rows):
            y=40+i*(height+6);p.setPen(QColor('#536d82'));p.drawText(12,int(y+height*.75),'方案 '+str(r['candidate']+1))
            width=(self.width()-180)*r['total_tons']/maximum
            coal=width*r['coal_tons']/max(1,r['total_tons'])
            p.fillRect(75,int(y),int(coal),int(height),QColor('#3e78ad'))
            p.fillRect(75+int(coal),int(y),max(0,int(width-coal)),int(height),QColor('#23a5ae'))
            p.drawText(85+int(width),int(y+height*.75),f'{r["total_tons"]:,.0f}')


class ProductWorkspace:
    def __init__(self,w):
        self.w=w;self.campaign=None;self.running=False;self.current_row=None;self.snapshot_plans=[]
        w.setStyleSheet(STYLE);w.setMinimumSize(1080,730)
        self.home_index=w.tabs.count();self.build_home()
        self.planning_index=w.tabs.count();self.build_planning()
        self.data_index=w.tabs.count();self.build_data()
        from study_ui import StudyWorkspace
        self.study=StudyWorkspace(w)
        self.study_index=w.tabs.addTab(self.study,'研究实验')
        from ui import MapView,fill,table
        from vehicle_conditions_ui import VehicleConditionsView
        self.vehicle_conditions=VehicleConditionsView(w,MapView,table,fill)
        self.vehicle_index=w.tabs.addTab(self.vehicle_conditions,'车辆与工况')
        self.nav_header=w.addToolBar('工作区');self.nav_header.setMovable(False)
        self.page_name=QLabel('运营总览');self.page_name.setStyleSheet('font-size:13pt;font-weight:600;color:#204765;padding:2px 14px;')
        self.nav_header.addWidget(self.page_name)
        self.project_badge=QLabel('尚未打开项目');self.project_badge.setStyleSheet('color:#698299;padding:0 15px;');self.nav_header.addWidget(self.project_badge)
        w.addToolBarBreak();w.insertToolBar(w.findChildren(type(self.nav_header))[0],self.nav_header)
        w.tabs.currentChanged.connect(self.page_changed)
        menu=w.menuBar().addMenu('项目维护')
        for title,fn in [('备份当前项目',self.backup),('从备份恢复为新项目',self.restore),('导出本地诊断包',self.diagnostics)]:
            action=menu.addAction(title);action.triggered.connect(lambda checked=False,f=fn:w.guarded(f))
        w.tabs.setCurrentIndex(self.home_index)

    def button(self,layout,label,fn,primary=False):
        b=QPushButton(label);b.setProperty('primary',primary);b.clicked.connect(lambda:self.w.guarded(fn));layout.addWidget(b);return b

    def title(self,layout,text,subtitle):
        h=QLabel(text);h.setProperty('role','title');layout.addWidget(h)
        s=QLabel(subtitle);s.setWordWrap(True);s.setProperty('role','muted');layout.addWidget(s)

    def build_home(self):
        page=QWidget();scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page)
        lay=QVBoxLayout(page);lay.setContentsMargins(24,20,24,20);lay.setSpacing(15)
        hero=QFrame();hero.setProperty('role','hero');hl=QVBoxLayout(hero);hl.setContentsMargins(24,18,24,20)
        t=QLabel('把矿场数据，变成运营决策');t.setStyleSheet('font-size:22pt;font-weight:600;');hl.addWidget(t)
        hl.addWidget(QLabel('路线需求 · 生产方案 · 资源比较 · 可追溯回放'))
        row=QHBoxLayout();self.button(row,'打开项目',self.w.choose_project);self.button(row,'新建矿场项目',self.w.new_project);row.addStretch();hl.addLayout(row);lay.addWidget(hero)
        cards=QHBoxLayout();self.home_cards={}
        for key,title in [('plan','当前待运行方案'),('result','正在查看的班次')]:
            box=QFrame();box.setProperty('role','card');bl=QVBoxLayout(box);bl.setContentsMargins(17,14,17,14)
            head=QLabel(title);head.setStyleSheet('font-size:11pt;font-weight:600;color:#284a66');bl.addWidget(head)
            value=QLabel('—');value.setProperty('role','metric');value.setStyleSheet('font-size:18pt;font-weight:600');value.setWordWrap(True);bl.addWidget(value)
            details=QLabel('打开项目后显示');details.setTextFormat(Qt.TextFormat.PlainText);details.setWordWrap(True);details.setProperty('role','muted');bl.addWidget(details)
            self.home_cards[key]=(value,details);cards.addWidget(box,1)
        lay.addLayout(cards)
        grid=QGridLayout()
        for i,(title,detail,label,fn) in enumerate([
            ('01  测算现有产能','选择车辆与启用设施，计算本班的煤、剥离量和补能需求。','配置运营方案',lambda:self.w.tabs.setCurrentIndex(1)),
            ('02  比较资源投入','在指定候选范围与共同种子下，比较运量和条件性费用。','资源方案测算',lambda:self.w.tabs.setCurrentIndex(self.planning_index)),
            ('03  检查任务执行','联动三维回放，查看车辆SOC、任务，以及独立审计结果。','查看三维回放',lambda:self.w.tabs.setCurrentIndex(3)),
            ('04  维护矿场模型','调整道路、方向与设施接入。检查通过后发布新版本。','进入地图编辑',lambda:self.w.tabs.setCurrentIndex(4))]):
            box=QFrame();box.setProperty('role','card');bl=QVBoxLayout(box);bl.setContentsMargins(18,15,18,16)
            h=QLabel(title);h.setStyleSheet('font-size:13pt;font-weight:600;color:#284a66;');bl.addWidget(h)
            d=QLabel(detail);d.setWordWrap(True);d.setProperty('role','muted');bl.addWidget(d);self.button(bl,label,fn);grid.addWidget(box,i//2,i%2)
        lay.addLayout(grid)
        self.readiness=QLabel('请打开项目。每次计算前会检查资源、道路可达性和磁盘空间。');self.readiness.setWordWrap(True);lay.addWidget(self.readiness)
        row=QHBoxLayout();self.button(row,'运行前检查',self.check);self.button(row,'备份项目',self.backup);self.button(row,'打开操作说明书',self.w.open_manual);row.addStretch();lay.addLayout(row);lay.addStretch()
        self.w.tabs.addTab(scroll,'运营总览')

    def attach_scenario(self):
        w=self.w;panel=w.tabs.widget(1);lay=panel.layout()
        legacy=w.legacy_panel.layout()
        self.plan_name=QLineEdit();self.plan_name.setPlaceholderText('方案名称，例如：现有车队—早班')
        self.plan_select=QComboBox();self.plan_select.setMinimumWidth(160)
        row=QHBoxLayout();row.addWidget(self.plan_name,1);self.button(row,'另存为方案',self.save_named)
        row.addWidget(self.plan_select,1);self.button(row,'载入方案',self.load_named)
        legacy.insertLayout(0,row)
        facilities=QGroupBox('启用设施（可选）');fl=QVBoxLayout(facilities)
        self.explicit=QCheckBox('指定实际启用的电铲与换电站；未勾选时使用矿场默认顺序')
        self.explicit.toggled.connect(self.toggle_explicit);fl.addWidget(self.explicit)
        lists=QHBoxLayout();self.shovel_list=QListWidget();self.station_list=QListWidget()
        for l in [self.shovel_list,self.station_list]:l.setMaximumHeight(130);l.setEnabled(False);lists.addWidget(l)
        fl.addLayout(lists);legacy.insertWidget(2,facilities)
        self.shovel_list.itemChanged.connect(self.count_checks);self.station_list.itemChanged.connect(self.count_checks)
        self.w.inputs['seed'].hide();form=self.w.inputs['seed'].parentWidget().layout()
        if hasattr(form,'labelForField') and form.labelForField(self.w.inputs['seed']):form.labelForField(self.w.inputs['seed']).hide()
        adv=QCheckBox('显示高级信息与复现种子');adv.toggled.connect(w.policy_info.setVisible);adv.toggled.connect(w.inputs['seed'].setVisible)
        if hasattr(form,'labelForField') and form.labelForField(w.inputs['seed']):adv.toggled.connect(form.labelForField(w.inputs['seed']).setVisible)
        w.policy_info.hide();legacy.insertWidget(3,adv)
        from shovel_mobility import DEFAULT_RATE,MAX_RATE
        mobility=QHBoxLayout()
        self.shovel_mobility=QCheckBox('按作业面计划微移电铲')
        self.shovel_rate=QSpinBox();self.shovel_rate.setRange(1,MAX_RATE)
        self.shovel_rate.setValue(DEFAULT_RATE);self.shovel_rate.setSuffix(' m / 24 h')
        self.shovel_rate.setEnabled(False);self.shovel_mobility.toggled.connect(self.shovel_rate.setEnabled)
        self.shovel_mobility.setToolTip('电铲在当前接入道路内分次移动，移位窗口暂停装载。')
        mobility.addWidget(self.shovel_mobility);mobility.addWidget(self.shovel_rate);mobility.addStretch()
        facilities.layout().addLayout(mobility)
        # A scroll container keeps facility selection usable at laptop resolutions.
        holder=QScrollArea();holder.setWidgetResizable(True);w.tabs.removeTab(1);holder.setWidget(panel);w.tabs.insertTab(1,holder,'运营方案')

    def toggle_explicit(self,active):
        for l in [self.shovel_list,self.station_list]:l.setEnabled(active)
        for k in ['shovel_count','station_count']:self.w.inputs[k].setEnabled(not active)
        if active:self.count_checks()

    def count_checks(self,*args):
        if not self.explicit.isChecked():return
        for key,l in [('shovel_count',self.shovel_list),('station_count',self.station_list)]:
            count=sum(l.item(i).checkState()==Qt.CheckState.Checked for i in range(l.count()))
            if count:self.w.inputs[key].setValue(count)

    def scenario(self):
        s={key:c.value() for key,c in self.w.inputs.items()}
        from vehicle_load import PROFILE,PROFILE_KEY
        s[PROFILE_KEY]=PROFILE
        if self.shovel_mobility.isChecked():
            from shovel_mobility import KEY
            s[KEY]=self.shovel_rate.value()
        if self.explicit.isChecked():
            for key,l in [('active_shovel_ids',self.shovel_list),('active_station_ids',self.station_list)]:
                s[key]=[l.item(i).data(Qt.ItemDataRole.UserRole) for i in range(l.count()) if l.item(i).checkState()==Qt.CheckState.Checked]
        return s

    def costs_targets(self):
        costs={k:float(c.text()) for k,c in self.w.costs.items() if c.text().strip()}
        costs['swap_fee_includes_energy']=self.w.bundle_fee.isChecked()
        targets={k:float(c.text()) for k,c in self.w.targets.items() if c.text().strip()}
        return costs,targets

    def save_named(self):
        if not self.w.project:raise ValueError('请先打开项目')
        costs,targets=self.costs_targets()
        p=save_plan(self.w.project,self.plan_name.text(),self.scenario(),costs,targets)
        self.refresh_plans();self.plan_select.setCurrentIndex(0);self.w.log.appendPlainText('已保存独立方案：'+p['name'])

    def refresh_plans(self):
        self.snapshot_plans=plans(self.w.project);self.plan_select.clear()
        for p in self.snapshot_plans:self.plan_select.addItem(p['name']+f' / r{p["mine_revision"]:04d}',p['id'])

    def apply_scenario(self,s):
        for k,c in self.w.inputs.items():c.setValue(s[k])
        from shovel_mobility import DEFAULT_RATE,scenario_rate
        rate=scenario_rate(s)
        self.shovel_rate.setValue(round(rate) or DEFAULT_RATE)
        self.shovel_mobility.setChecked(bool(rate))
        explicit='active_shovel_ids' in s or 'active_station_ids' in s
        self.explicit.setChecked(False)
        for key,l in [('active_shovel_ids',self.shovel_list),('active_station_ids',self.station_list)]:
            kinds={'coal_shovel','overburden_shovel'} if key=='active_shovel_ids' else {'swap_station'}
            count=s['shovel_count'] if key=='active_shovel_ids' else s['station_count']
            values=s.get(key,[f['id'] for f in self.w.mine['facilities'] if f['type'] in kinds][:count])
            for i in range(l.count()):l.item(i).setCheckState(Qt.CheckState.Checked if l.item(i).data(Qt.ItemDataRole.UserRole) in values else Qt.CheckState.Unchecked)
            available={l.item(i).data(Qt.ItemDataRole.UserRole) for i in range(l.count())}
            if set(values)-available:self.w.log.appendPlainText('已保存方案引用当前地图已移除的设施，请重新勾选、检查并保存。原运行仍保留。')
        self.explicit.setChecked(explicit)

    def load_named(self):
        if self.w.process:raise ValueError('请先等待或停止计算')
        index=self.plan_select.currentIndex()
        if index<0:raise ValueError('尚无已保存方案')
        p=self.snapshot_plans[index]
        if not compatible_plan(self.w.project,p):raise ValueError('该方案绑定其他矿场版本，请先在地图编辑中切换对应版本，不能静默套用')
        self.apply_scenario(p['scenario']);self.plan_name.setText(p['name']+'—副本')
        for k,c in self.w.costs.items():c.setText(str(p['costs'].get(k,'')))
        self.w.bundle_fee.setChecked(p['costs'].get('swap_fee_includes_energy',False))
        for k,c in self.w.targets.items():c.setText(str(p['targets'].get(k,'')))
        self.w.log.appendPlainText('已载入方案副本；点击保存运营方案后生效，原方案保留。')

    def project_changed(self):
        w=self.w
        if not w.project:return
        self.refresh_plans()
        for l,kinds in [(self.shovel_list,{'coal_shovel','overburden_shovel'}),(self.station_list,{'swap_station'})]:
            l.blockSignals(True);l.clear()
            for f in w.mine['facilities']:
                if f['type'] in kinds:
                    item=QListWidgetItem(f['label']+' / '+f['id']);item.setData(Qt.ItemDataRole.UserRole,f['id'])
                    item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(Qt.CheckState.Unchecked);l.addItem(item)
            l.blockSignals(False)
        self.apply_scenario(w.project.meta['scenario']);self.refresh_home();self.refresh_campaigns();self.refresh_datasets()

    def refresh_home(self):
        w=self.w
        if not w.project:return
        from traffic_runtime import NAMES, inputs as traffic_inputs, scenario_revision
        mode=w.preset.currentData()
        revision=w.project.current_revision
        scope='SS-AMBC · 目前表单'
        if mode=='ss_ambc':
            s=self.scenario()
            scope+=('已保存' if s==w.project.meta['scenario'] else '有未保存设置')
        else:
            s=dict(shovel_count=10,station_count=5,battery_packs_per_station=5,
                   **{key:field.value() for key,field in w.traffic_controls.items()})
            options=dict(preset=mode,arm=w.traffic_arm.currentData(),**s)
            if mode=='custom':options['incidents']=w.incident_plan
            scope=NAMES[mode]
            try:
                revision=scenario_revision(w.project,mode)
                saved=traffic_inputs(w.project,revision,options)
                scope+=(' · 目前表单已保存' if saved==w.project.meta.get('research_scenario') else ' · 目前表单有未保存设置')
            except (ValueError,KeyError,OSError) as error:
                scope+=' · '+str(error)
        plan_value,plan_detail=self.home_cards['plan']
        plan_value.setText(f'{s["truck_count"]} 车 / {s["shovel_count"]} 铲 / {s["station_count"]} 站')
        plan_detail.setText(f'{scope}\n矿场 r{revision:04d} · {s["shift_min"]:g} min · 每站 {s["battery_packs_per_station"]} 个名额 · 种子 {s["seed"]}')
        r=w.result; actual_value,actual_detail=self.home_cards['result']
        actual_value.setText(f'{r["kpi"]["total_tons"]:,.1f} t' if r else '暂无运行')
        if r:
            p=r['parameters']; audit='审计通过' if r['audit']['passed'] else '审计未通过'
            actual_detail.setText(f'{r.get("display_method","SS-AMBC")} · {audit}\n矿场 r{r.get("mine_revision",0):04d} · '
                                  f'{p["truck_count"]} 车 · {p["shift_min"]:g} min · 种子 {p["seed"]}')
        else:
            actual_detail.setText('运行后，此处显示所选历史班次的参数和审计。')
        self.project_badge.setText(w.project.meta['name']+'  ·  '+('计算中' if w.process else '就绪'))
        self.readiness.setText('当前工作流：在运营方案选择预设 → 保存并运行 → 查看审计与回放 → 重算费用 → 导出。\n资源方案测算使用原 SS-AMBC。扩展道路的参数来源可在地图中查看。')

    def page_changed(self,index):
        w=self.w;self.page_name.setText(w.tabs.tabText(index))
        if index==self.home_index:self.refresh_home()
        if index==self.planning_index:self.refresh_campaigns()
        if index==self.data_index:self.refresh_datasets()
        if index==self.vehicle_index:w.guarded(self.vehicle_conditions.refresh_project)
        if index==self.study_index:w.guarded(self.study.load)
        # Context panels consume map space only where they carry useful information.
        if getattr(w,'focus_3d_state',None) is None:
            from PySide6.QtWidgets import QDockWidget
            for dock in w.findChildren(QDockWidget):
                if dock.windowTitle()=='对象属性与来源':dock.setVisible(index in {0,3,4})

    def check(self):
        if not self.w.project:raise ValueError('请先打开项目')
        report=preflight(self.w.project,self.scenario())
        text='\n'.join({'error':'阻断','warning':'提示','info':'说明'}[i['level']]+'：'+i['message'] for i in report['issues'])
        self.readiness.setText(text);self.w.log.appendPlainText(text)
        QMessageBox.information(self.w,'运行前检查：'+('通过' if report['passed'] else '需处理'),text)

    def build_planning(self):
        from ui import table
        page=QWidget();scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page)
        lay=QVBoxLayout(page);lay.setContentsMargins(20,18,20,20)
        self.title(lay,'资源方案测算','指定候选范围，使用共同种子比较。只计算最终SS-AMBC，不重跑研究基线。')
        self.axes={};row=QHBoxLayout()
        for key,label in zip(RESOURCE_KEYS,RESOURCE_NAMES):
            box=QVBoxLayout();box.addWidget(QLabel(label+'候选数量'));edit=QLineEdit();edit.setPlaceholderText('例如 80,100,120');box.addWidget(edit);row.addLayout(box);self.axes[key]=edit
        lay.addLayout(row)
        row=QHBoxLayout();self.button(row,'填入当前配置',self.use_current)
        row.addWidget(QLabel('每方案共同种子数'));self.reps=QSpinBox();self.reps.setRange(1,20);self.reps.setValue(3);row.addWidget(self.reps)
        row.addWidget(QLabel('起始种子'));self.seed=QSpinBox();self.seed.setRange(0,2147483600);self.seed.setValue(20916001);row.addWidget(self.seed);row.addStretch();lay.addLayout(row)
        note=QLabel('生产目标与计费参数读取“结果与费用”页面。所有候选使用相同模型、班次和种子。资源按当前已选设施顺序取用；缺失费用只展示已计费用，不给经济推荐。');note.setWordWrap(True);note.setProperty('role','muted');lay.addWidget(note)
        row=QHBoxLayout();self.start_button=self.button(row,'创建并运行比较',self.start_campaign,True)
        self.resume_button=self.button(row,'继续未完成比较',self.resume_campaign)
        self.stop_button=self.button(row,'停止批量计算',self.stop_campaign)
        self.button(row,'重算比较费用',self.reprice_campaign)
        self.button(row,'导出比较报告',self.export_campaign);row.addStretch();lay.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('已保存比较'));self.campaign_select=QComboBox();row.addWidget(self.campaign_select,1);self.button(row,'载入比较',self.load_campaign);lay.addLayout(row)
        self.matrix_button=self.button(row,'归档对比矩阵',self.show_resource_matrix)
        self.button(row,'本批次达标与增容',self.show_campaign_decision)
        self.campaign_status=QLabel('尚未创建比较。每批最多36种资源组合，比较范围由用户定义。');self.campaign_status.setWordWrap(True);lay.addWidget(self.campaign_status)
        self.chart=ComparisonChart();lay.addWidget(self.chart)
        self.compare_table=table(['方案 / 车铲站电池','已完成','总量 t','煤 / 剥离 t','最低到站SOC','单位费用','结论'])
        self.compare_table.setMinimumHeight(200);lay.addWidget(self.compare_table)
        self.w.tabs.addTab(scroll,'资源方案测算')

    def use_current(self):
        if not self.w.project:raise ValueError('请先打开项目')
        s=self.scenario()
        for k,e in self.axes.items():e.setText(str(s[k]))

    def show_resource_matrix(self):
        from operations_insights import ResourceMatrix
        from ui import table,fill
        if getattr(self,'resource_matrix',None):self.resource_matrix.deleteLater()
        self.resource_matrix=ResourceMatrix(self.w,table,fill)
        self.resource_matrix.show()
        return self.resource_matrix

    def show_campaign_decision(self):
        if not self.campaign:raise ValueError('请先载入已保存比较。')
        matrix=self.show_resource_matrix()
        path=self.w.project.root/'campaigns'/f'{self.campaign["id"]}.json'
        row=next((i for i in range(matrix.source.count()) if matrix.source.itemData(i)==path),None)
        if row is None:
            matrix.close()
            raise ValueError('当前批次尚未保存。')
        matrix.source.setCurrentIndex(row)
        return matrix

    def start_campaign(self):
        if not self.w.project:raise ValueError('请先打开项目')
        if self.w.process or self.running:raise ValueError('已有计算正在运行')
        def values(edit):
            try:return [int(v.strip()) for v in edit.text().replace('，',',').split(',') if v.strip()]
            except ValueError:raise ValueError('资源数量请用整数和逗号填写')
        axes=[values(e) for e in self.axes.values()]
        candidates=build_candidates(self.scenario(),*axes);costs,targets=self.costs_targets()
        seeds=list(range(self.seed.value(),self.seed.value()+self.reps.value()))
        previous=[r.get('elapsed_seconds') for r in self.w.project.results() if r.get('elapsed_seconds')]
        estimate=''
        if previous:
            import statistics
            estimate=f'\n按已有运行粗估串行计算约{statistics.median(previous)*len(candidates)*len(seeds)/60:.0f}分钟，资源和班次变化会影响实际用时。'
        message=f'将比较{len(candidates)}种配置 × {len(seeds)}个共同种子，共{len(candidates)*len(seeds)}次运营计算。'+estimate+'\n已存在且完全兼容的运行会复用。\n不修改当前方案和研究归档，随时可停止并继续。是否开始？'
        if QMessageBox.question(self.w,'确认计算范围',message)!=QMessageBox.StandardButton.Yes:return
        self.campaign=new_campaign(self.w.project,candidates,seeds,costs,targets);self.running=True;self.persist();self.next_run()

    def persist(self):
        write(self.w.project.root/'campaigns'/f'{self.campaign["id"]}.json',self.campaign);self.render_campaign()

    def next_run(self):
        if not self.running:return
        if self.w.project.current_revision!=self.campaign['mine_revision']:
            self.running=False;self.campaign['state']='paused';self.persist();raise ValueError('模型版本变化，比较已暂停')
        row=next((r for r in self.campaign['rows'] if r['state'] in {'pending','interrupted'}),None)
        if row is None:
            self.running=False;self.campaign['state']='completed_with_failures' if any(r['state']=='failed' for r in self.campaign['rows']) else 'completed';self.persist();self.w.refresh_results();self.refresh_home();self.w.refresh_enabled();return
        signatures=computation_signatures(self.w.project,row['scenario'],self.campaign['mine_revision'])
        if row['signature'] not in signatures:
            self.running=False;self.campaign['state']='paused';self.persist()
            raise ValueError('批次计算输入已变化。请先恢复兼容版本，或新建比较。')
        cached=resolve_cached(self.w.project,signatures,self.campaign['mine_revision'])
        if cached:
            row.update(state='succeeded',run_id=cached['run_id'],reused=True,signature=cached['computation_signature']);self.persist();QTimer.singleShot(1,self.next_run);return
        row.update(state='running',signature=signatures[0]);self.current_row=row;self.campaign['state']='running';self.persist()
        self.w.submit('run',{'scenario':row['scenario'],'mine_revision':self.campaign['mine_revision']})

    def job_done(self,job):
        if self.current_row is None:return False
        row=self.current_row;self.current_row=None
        if job['state']=='succeeded':
            r=read(self.w.project.root/job['output']);row.update(state='succeeded',run_id=r['run_id'],reused=False)
        elif job['state']=='cancelled':row.update(state='interrupted',message='用户停止，未完成结果不参与推荐')
        else:row.update(state='failed',message=job.get('message','计算失败'))
        self.persist()
        if self.running:QTimer.singleShot(100,lambda:self.w.guarded(self.next_run))
        else:self.campaign['state']='paused';self.persist()
        self.w.refresh_enabled()
        return True

    def stop_campaign(self):
        self.running=False
        if self.w.process and self.current_row is not None:self.w.cancel_job()
        elif self.campaign:self.campaign['state']='paused';self.persist()
        self.w.refresh_enabled()

    def resume_campaign(self):
        if self.w.process or self.running:raise ValueError('已有计算正在运行')
        if not self.campaign:raise ValueError('请先载入未完成比较')
        if self.campaign['mine_sha256']!=__import__('core').sha(self.w.project.model_dir()/'mine.json'):raise ValueError('矿场已改变，请先切回原版本')
        for row in self.campaign['rows']:
            if row['signature'] not in computation_signatures(self.w.project,row['scenario'],self.campaign['mine_revision']):
                raise ValueError('计算版本或参数已改变，请切回兼容版本或新建比较。已完成记录会保留。')
        for row in self.campaign['rows']:
            if row['state']=='running':row['state']='interrupted'
        self.running=True;self.next_run()

    def refresh_campaigns(self):
        if not self.w.project:return
        current=self.campaign_select.currentData();self.campaign_select.clear()
        for p in sorted((self.w.project.root/'campaigns').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            c=read(p);self.campaign_select.addItem(c['created'][:19]+f' / {len(c["rows"])}次 / '+c['state'],c['id'])
        i=self.campaign_select.findData(current)
        if i>=0:self.campaign_select.setCurrentIndex(i)

    def load_campaign(self):
        if self.w.process or self.running:raise ValueError('请先停止当前计算')
        identity=self.campaign_select.currentData()
        if not identity:raise ValueError('尚无已保存比较')
        self.campaign=read(self.w.project.root/'campaigns'/f'{identity}.json');self.render_campaign()

    def render_campaign(self):
        if not self.campaign:return
        from ui import fill,number
        output=compare_campaign(self.w.project,self.campaign);rows=[]
        all_goals=all(key in self.campaign['targets'] for key in ('total_tons','coal_tons','spoil_tons'))
        for s in output['summaries']:
            label='/'.join(str(s['scenario'][k]) for k in RESOURCE_KEYS)
            decision='未完成或审计/目标未满足' if not s['qualified'] else '费用缺项' if not s.get('economic_eligible') else '可比较'
            if all_goals and s['candidate']==output['recommended_candidate']:decision='达标且单位费用最低'
            if s['failures']:decision+='；保留失败记录'
            rows.append([f'{s["candidate"]+1} · '+label,f'{s["completed"]}/{s["expected"]}',number(s['total_tons'],0),
                         number(s['coal_tons'],0)+' / '+number(s['spoil_tons'],0),number(s.get('lowest_arrival_soc_pct'),2),number(s['unit_cost'],3),decision])
        fill(self.compare_table,rows);self.chart.set_rows(output['summaries'])
        done=sum(r['state']=='succeeded' for r in self.campaign['rows']);failed=sum(r['state']=='failed' for r in self.campaign['rows'])
        message=f'状态：{self.campaign["state"]}　已完成{done}/{len(self.campaign["rows"])}　失败{failed}。'
        if output['missing_costs']:message+=' 缺少'+str(len(output['missing_costs']))+'项计费参数，暂不作经济推荐。'
        message+=' 目标按每个种子逐次检查，结果仅限已测试候选。'
        self.campaign_status.setText(message);self.refresh_campaigns()

    def export_campaign(self):
        if not self.campaign:raise ValueError('请先载入比较')
        folder=QFileDialog.getExistingDirectory(self.w,'导出方案比较',str(self.w.project.root/'reports'))
        if folder:
            path=export_comparison(self.w.project,self.campaign,folder)
            from PySide6.QtGui import QTextDocument,QPdfWriter,QPageSize
            doc=QTextDocument();doc.setHtml(path.with_suffix('.html').read_text(encoding='utf8'))
            pdf=QPdfWriter(str(path.with_suffix('.pdf')));pdf.setPageSize(QPageSize(QPageSize.PageSizeId.A4));pdf.setResolution(150);doc.print_(pdf)
            self.w.log.appendPlainText('比较PDF、HTML、CSV及JSON已导出：'+str(path))

    def reprice_campaign(self):
        if not self.campaign:raise ValueError('请先载入比较')
        if self.running:raise ValueError('请在批量计算停止后重算费用')
        costs,targets=self.costs_targets()
        from operations import cost_coverage,validate_targets
        cost_coverage(costs);validate_targets(targets)
        self.campaign.setdefault('valuation_history',[]).append(dict(costs=self.campaign['costs'],targets=self.campaign['targets'],replaced=stamp()))
        self.campaign.update(costs=costs,targets=targets);self.persist();self.w.log.appendPlainText('比较费用与目标已重算，未重新运行仿真，旧计费假设已保留。')

    def backup(self):
        if not self.w.project:raise ValueError('请先打开项目')
        if self.w.process:raise ValueError('请在计算结束或停止后备份，保证项目快照一致')
        path,_=QFileDialog.getSaveFileName(self.w,'保存项目备份',str(self.w.project.root.parent/(self.w.project.root.name+'_'+time.strftime('%Y%m%d_%H%M%S')+'.zip')),'项目备份 (*.zip)')
        if path:
            self.w.save_scenario();result=backup_project(self.w.project,path)
            QMessageBox.information(self.w,'项目备份完成',f'已校验{result["files"]}个文件。\n'+path)

    def restore(self):
        if self.w.process:raise ValueError('请先停止计算')
        archive,_=QFileDialog.getOpenFileName(self.w,'选择项目备份','','项目备份 (*.zip)')
        if not archive:return
        from locations import PROJECTS_HOME
        parent=QFileDialog.getExistingDirectory(self.w,'选择恢复父目录（D盘）',str(PROJECTS_HOME))
        if not parent:return
        name,ok=QInputDialog.getText(self.w,'恢复为新项目','新文件夹名称：',text=Path(archive).stem+'_恢复')
        if ok:self.w.open_project(restore_backup(archive,parent,name))

    def diagnostics(self):
        if not self.w.project:raise ValueError('请先打开项目')
        path,_=QFileDialog.getSaveFileName(self.w,'导出本地诊断包（可能含本机路径）','诊断包.zip','ZIP (*.zip)')
        if path:diagnostic_bundle(self.w.project,path,self.w.log.toPlainText());self.w.log.appendPlainText('诊断包已本地导出，未上传：'+path)

    def build_data(self):
        from ui import table
        page=QWidget();lay=QVBoxLayout(page);lay.setContentsMargins(20,18,20,18)
        self.title(lay,'历史任务与数据检查','导入标准任务CSV，检查时间、距离、SOC和重复记录，并查看路线/载荷分组统计。')
        row=QHBoxLayout();self.button(row,'下载CSV模板',self.data_template);self.button(row,'导入任务CSV',self.data_import,True)
        self.datasets=QComboBox();row.addWidget(self.datasets,1);self.button(row,'查看导入记录',self.data_load);lay.addLayout(row)
        self.data_status=QLabel('尚未导入数据。导入不会自动修改能耗查询库或冻结策略。');self.data_status.setWordWrap(True);lay.addWidget(self.data_status)
        self.data_table=table(['起点','终点','载荷','任务数','净SOC / km','时间 min / km']);lay.addWidget(self.data_table,1)
        self.data_issues=QLabel('标准单位：时间包含时区，距离km，SOC为0—100个百分点。净SOC回升保留并标记，不直接认定为再生制动。');self.data_issues.setWordWrap(True);lay.addWidget(self.data_issues)
        note=QLabel('当前导入提供任务尺度描述统计。轨迹匹配、重新标定与独立验证仍需按研究流程完成，并人工确认后发布新的需求模型；任务汇总不等于切片实测。');note.setWordWrap(True);note.setProperty('role','muted');lay.addWidget(note)
        self.w.tabs.addTab(page,'历史数据')

    def data_template(self):
        from data_intake import export_template
        file,_=QFileDialog.getSaveFileName(self.w,'保存任务CSV模板','标准任务模板.csv','CSV (*.csv)')
        if file:export_template(file);self.w.log.appendPlainText('模板及字段说明已导出：'+file)

    def data_import(self):
        if not self.w.project:raise ValueError('请先打开项目')
        file,_=QFileDialog.getOpenFileName(self.w,'导入UTF-8标准任务CSV','','CSV (*.csv)')
        if file:self.w.submit('data_import',{'file':file})

    def refresh_datasets(self):
        if not self.w.project:return
        self.datasets.clear()
        for p in sorted((self.w.project.root/'datasets').glob('*/quality_report.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            r=read(p);self.datasets.addItem(r['source_name']+' / '+str(r['accepted'])+'条有效任务',r['id'])

    def data_load(self):
        identity=self.datasets.currentData()
        if not identity:raise ValueError('尚无已导入记录')
        self.show_dataset(read(self.w.project.root/'datasets'/identity/'quality_report.json'))

    def show_dataset(self,r):
        from ui import fill,number
        self.refresh_datasets();i=self.datasets.findData(r['id']);self.datasets.setCurrentIndex(i)
        self.data_status.setText(f'有效任务{r["accepted"]}条；排除{r["excluded_count"]}条；车辆{r["vehicle_count"]}辆。原文件SHA-256：'+r['source_sha256'][:16]+'…')
        fill(self.data_table,[(g['from_id'],g['to_id'],'重载' if g['payload_state']=='loaded' else '空载',g['n'],number(g['net_soc_pct_per_km'],3),number(g['travel_min_per_km'],3)) for g in r['groups']])
        self.data_issues.setText('质量标记：'+str(r['quality_counts'])+'\n排除示例：'+'；'.join(f'第{i["line"]}行 '+i['reason'] for i in r['excluded'][:5]))
