"""Read-only bottleneck drill-down and resource comparison for saved runs."""
from collections import defaultdict
from math import isclose

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QPushButton, QSplitter, QTableView,
                               QVBoxLayout)

from bottlenecks import CATEGORIES, build_intervals, rank_waits
from archived_replay import ReplayLibrary
from core import ASSETS, evaluate, read
from operations import RESOURCE_KEYS, compare_campaign, cost_coverage
from operations_charts import ActivityStrip, MatrixCharts
from ordinary_mcf import CONTROL_LABEL, LABEL
from replay_events import replay_clock
from research_matrix import ASSET as TRAFFIC_ARCHIVE, traffic_cells
from resource_decision import GOALS, actual_facilities, capacity_gain, inspect_cell as check_targets, price_cell
from resource_detail_ui import CapacityDetails, configuration
from rerun_catalog import ARCHIVE as RERUN_ARCHIVE, GROUPS as RERUN_GROUPS, RerunCatalog


def numeric(value,digits=1):
    return '—' if value is None else f'{value:,.{digits}f}'


def legend(text):
    label=QLabel(text);label.setWordWrap(True)
    return label


def title(text):
    label=QLabel(text);label.setStyleSheet('font-size:17px;font-weight:600;color:#214968;padding:7px 0')
    return label


class IntervalModel(QAbstractTableModel):
    columns=('车辆','活动','道路／设施','班次开始','班次结束','持续 min')

    def __init__(self,parent):
        super().__init__(parent);self.rows=[];self.names={}

    def replace(self,rows):
        self.beginResetModel();self.rows=rows;self.endResetModel()

    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.columns)

    def headerData(self,section,orientation,role):
        if role==Qt.ItemDataRole.DisplayRole and orientation==Qt.Orientation.Horizontal:
            return self.columns[section]

    def data(self,index,role):
        if not index.isValid() or role not in (Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.ToolTipRole):return None
        row=self.rows[index.row()]
        return (row.vehicle,row.activity,self.names.get(row.place,row.place),replay_clock(row.start),
                replay_clock(row.end),numeric(row.seconds/60,2))[index.column()]


class BottleneckDialog(QDialog):
    def __init__(self,window,table,fill):
        super().__init__(window)
        self.window=window
        self.make_table=table;self.fill=fill
        self.ranked_filter=None
        self.setWindowTitle('运行瓶颈 · 时间构成与回放')
        self.resize(1130,700)
        self.setModal(True)
        self.events,totals,budget=build_intervals(window.traffic_replay,window.replay,window.wait_model.events,
                                                  getattr(window,'return_times',{}),window.replay_end_s)
        self.categories=[*CATEGORIES,'待派及未归类']
        totals['待派及未归类']=max(0.,budget-sum(totals.values()))
        stats=QVBoxLayout(self)
        stats.addWidget(title('班次用时构成'))
        current=window.rerun_replay.result if window.rerun_replay else window.result
        method=current.get('display_method','SS-AMBC')
        stats.addWidget(legend(f'{method}　·　{window.replay_total} 辆车　·　班次 {window.replay_end_s/60:g} min。'
                               '按全车队班次车时计算占比。换电排队计入排队，换电列为实际作业。'))
        self.activity_strip=ActivityStrip(self.categories,totals,budget,self)
        stats.addWidget(self.activity_strip)
        split=QSplitter(Qt.Orientation.Vertical);stats.addWidget(split,1)
        self.summary=table(['活动','累计 车·h','占全班车时','可定位区间'])
        fill(self.summary,[(kind,numeric(totals[kind]/3600,2),
                            f'{100*totals[kind]/budget:.1f}%' if budget else '—',
                            f'{len(self.events[kind]):,}' if kind in self.events else '—') for kind in self.categories])
        split.addWidget(self.summary)
        self.summary.setMinimumHeight(291)
        from PySide6.QtWidgets import QWidget
        page=QWidget();detail=QVBoxLayout(page);split.addWidget(page)
        split.setSizes([300,335])
        controls=QHBoxLayout();detail.addLayout(controls)
        self.vehicle=QLineEdit();self.vehicle.setPlaceholderText('车辆编号')
        self.location=QLineEdit();self.location.setPlaceholderText('设施／道路／活动')
        self.count=QLabel()
        controls.addWidget(self.vehicle,1);controls.addWidget(self.location,2);controls.addWidget(self.count)
        self.model=IntervalModel(self)
        self.model.names={f['id']:f'{f["label"]} · {f["id"]}' for f in window.replay_map.mine['facilities']}
        view=QTableView();self.detail=view;view.setModel(self.model);view.setAlternatingRowColors(True)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);view.verticalHeader().hide()
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);detail.addWidget(view,1)
        self.help=legend('选中上方活动查看逐车区间，按时长降序。点击下方一行跳转至该车和该区间。')
        detail.addWidget(self.help)
        self.summary.currentCellChanged.connect(self.refresh)
        self.activity_strip.picked.connect(lambda index:self.summary.setCurrentCell(index,0))
        self.vehicle.textChanged.connect(self.refresh);self.location.textChanged.connect(self.refresh)
        view.clicked.connect(self.jump)
        close=QPushButton('关闭');close.clicked.connect(self.close);stats.addWidget(close)
        actions=QHBoxLayout();stats.insertLayout(stats.count()-1,actions)
        show_rank=QPushButton('排队热点排行');show_rank.clicked.connect(self.show_rank);actions.addWidget(show_rank)
        self.clear_rank=QPushButton('清除排行筛选');self.clear_rank.clicked.connect(self.clear_rank_filter);self.clear_rank.hide();actions.addWidget(self.clear_rank)
        actions.addStretch()
        self.summary.setCurrentCell(self.categories.index('排队'),0)
        self.refresh()

    def refresh(self,*_):
        index=self.summary.currentRow()
        if index<0:return
        self.activity_strip.choose(index)
        kind=self.categories[index]
        vehicle=self.vehicle.text().strip().casefold();place=self.location.text().strip().casefold()
        rows=[row for row in self.events.get(kind,()) if vehicle in row.vehicle.casefold() and
              place in (self.model.names.get(row.place,row.place)+' '+row.activity).casefold()]
        qualifier=''
        if kind=='排队' and self.ranked_filter:
            group,by_hour=self.ranked_filter
            if by_hour:
                left,right=group*3600,(group+1)*3600
                rows=[row for row in rows if row.start<right and row.end>left]
                qualifier=f' · {replay_clock(left)}–{replay_clock(right)}'
            else:
                rows=[row for row in rows if row.place==group]
                qualifier=' · '+self.model.names.get(group,group)
        self.clear_rank.setVisible(bool(self.ranked_filter))
        self.model.replace(rows)
        self.count.setText(f'{kind} · {len(rows):,} 段'+qualifier)
        if kind not in self.events:
            self.help.setText('该项为班次剩余车时，包括待派及未明确标注的区间。')
        else:self.help.setText('点击一条区间跳转到相应车辆、设施或路段及班次时刻。')

    def clear_rank_filter(self):
        self.ranked_filter=None
        self.refresh()

    def show_rank(self):
        if getattr(self,'rank_dialog',None):self.rank_dialog.deleteLater()
        dialog=QDialog(self);self.rank_dialog=dialog
        dialog.setWindowTitle('排队热点排行');dialog.resize(820,480);dialog.setModal(True)
        layout=QVBoxLayout(dialog);layout.addWidget(title('排队热点排行'))
        mode=QComboBox();mode.addItem('按设施和路段',False);mode.addItem('按班次小时',True);layout.addWidget(mode)
        layout.addWidget(legend('按全车队累计排队时长排序。跨小时等待按区间切分，点击一行查看涉及车辆。'))
        rankings=self.make_table(['设施／路段或班次时段','累计排队 车·min','涉及车辆']);layout.addWidget(rankings,1)
        rows=[]

        def render():
            by_hour=mode.currentData()
            rows[:]=rank_waits(self.events['排队'],by_hour)
            self.fill(rankings,[(f'{replay_clock(key*3600)}–{replay_clock(min((key+1)*3600,self.window.replay_end_s))}'
                                 if by_hour else self.model.names.get(key,key),numeric(seconds/60,1),count)
                                for key,seconds,count in rows])

        def inspect(row,_column):
            self.ranked_filter=(rows[row][0],mode.currentData())
            self.vehicle.clear();self.location.clear()
            self.summary.setCurrentCell(self.categories.index('排队'),0)
            self.refresh();dialog.accept()

        mode.currentIndexChanged.connect(render);rankings.cellClicked.connect(inspect)
        close=QPushButton('返回班次用时');close.clicked.connect(dialog.close);layout.addWidget(close)
        render();dialog.show()
        return dialog,mode,rankings

    def jump(self,index):
        event=self.model.rows[index.row()]
        self.accept()
        w=self.window
        if w.replay_views.currentIndex()==w.history_tab:w.replay_views.setCurrentIndex(0)
        moment=event.seek_time
        if event.category=='排队' and self.ranked_filter and self.ranked_filter[1]:
            moment=max(moment,self.ranked_filter[0]*3600)
        w.seek_replay_time(moment)
        w.locate_replay_vehicle(event.vehicle)
        location=self.model.names.get(event.place,event.place)
        hint=f'{event.activity} · {event.vehicle} · {location} · {replay_clock(event.start)}–{replay_clock(event.end)}'
        w.details.appendPlainText('\n'+hint)
        w.statusBar().showMessage(hint,16000)


def local_cells(project,campaign):
    comparison=compare_campaign(project,campaign)
    grouped=defaultdict(list)
    for row in campaign['rows']:grouped[row['candidate']].append(row)
    cells=[]
    for sample in comparison['summaries']:
        entries=[]
        configuration_values=[sample['scenario'][k] for k in RESOURCE_KEYS]
        for row in grouped[sample['candidate']]:
            result=None
            if row['state']=='succeeded' and row.get('run_id'):
                file=project.path(f'runs/{row["run_id"]}/result.json')
                if file.is_file():
                    value=read(file)
                    if value.get('computation_signature')==row['signature']:result=value
            unit=evaluate(result,campaign['costs'],campaign['targets'])['unit_cost'] if result else None
            entries.append(dict(seed=row['scenario']['seed'],tonnes=result['kpi']['total_tons'] if result else None,
                                coal=result['kpi']['coal_tons'] if result else None,
                                spoil=result['kpi']['spoil_tons'] if result else None,
                                facilities=actual_facilities(result,configuration_values) if result else {},
                                digest=result.get('replay_sha256') if result else None,
                                run_id=result['run_id'] if result else None,
                                cost=unit,audit=result['audit']['passed'] if result else None,
                                physical=result.get('physical_audit',{}).get('passed') if result else None,
                                violations=result['audit'].get('violation_count') if result else None))
        from vehicle_load import PROFILE_KEY
        cells.append(dict(case=project.meta['case'],configuration=configuration_values,
                          load_profile=sample['scenario'].get(PROFILE_KEY),
                          method='local',label='SS-AMBC',tonnes=sample['total_tons'],cost=sample['unit_cost'],
                          counts=[sum(r['audit'] is True for r in entries),sample['expected']],entries=entries,
                          cost_ready=not comparison['missing_costs'], coverage=sample['completed']))
    return cells


class ResourceMatrix(QDialog):
    validation_method = LABEL
    archive_headers = ['种子','总运量 t','班次示例单位费用','完整审计','物理审计','违规数']
    decision_headers = archive_headers+['采煤 t','剥离 t','三项目标']
    traffic_headers = ['种子','总运量 t','采煤 t','剥离 t','最低到站 SOC %','单位费用 / t','完整审计','运量目标']
    narrow_headers = ['总等待 车·min','最低返场 SOC %']
    ordinary_headers = ['装载排队 车·min','总等待 车·min','按时返场']
    validation_headers = ['种子','总运量 t','装载等待 车·min','总等待 车·min','按时返场','独立审计']
    recovery_headers = ['种子','总运量 t','采煤 t','剥离 t','到站 SOC %','单位费用 / t','完整审计','运量目标',
                        '装载等待\n车·min','换电等待\n车·min','总等待\n车·min','按时返场']
    rerun_headers = ['种子','总运量 t','采煤 t','剥离 t','班次总费用','单位费用 / t','完整审计','三项目标']

    def __init__(self,window,table,fill):
        super().__init__(window)
        self.window=window
        self.project=window.project
        self.replay_library=ReplayLibrary(self.project) if self.project else None
        self.replay_links=()
        self.visible_entries=[]
        self.goal_overrides={}
        self.fill=fill;self.make_table=table
        self.archive=read(ASSETS/'study_archive/resource_matrix.json')
        self.traffic_archive=read(TRAFFIC_ARCHIVE) if TRAFFIC_ARCHIVE.is_file() else None
        validation_asset=ASSETS/'study_archive/ordinary_validation_matrix.json'
        self.validation_archive=read(validation_asset) if validation_asset.is_file() else None
        recovery_asset=ASSETS/'study_archive/recovery_matrix.json'
        self.recovery_archive=read(recovery_asset) if recovery_asset.is_file() else None
        self.setWindowTitle('资源方案对比矩阵')
        self.setModal(True);self.resize(1160,740)
        layout=QVBoxLayout(self);layout.addWidget(title('资源方案对比矩阵'))
        controls=QHBoxLayout();layout.addLayout(controls)
        self.source=QComboBox()
        self.reruns=RerunCatalog() if (RERUN_ARCHIVE/'完整重跑汇总.json').is_file() else None
        if self.reruns:self.source.addItem('工作台重跑 · 2026-12-02','rerun')
        self.source.addItem(self.archive['label'],'v12')
        if self.traffic_archive:
            self.source.addItem('交通与短窗微批研究（3 个配对种子）','traffic')
            if self.traffic_archive.get('narrow_stress'):
                self.source.addItem('窄路压力测试（4 个独立种子）','narrow_stress')
        if self.validation_archive:
            self.source.addItem('到铲预测验证配对（5 个种子）','eta_validation')
        if self.recovery_archive:
            self.source.addItem('设施停运与换电站复运（20 个种子）','recovery')
        if self.project:
            for path in sorted((self.project.root/'campaigns').glob('*.json'),reverse=True):
                saved=read(path)
                if saved.get('schema')=='resource-campaign.v1':
                    self.source.addItem('本项目批次 · '+saved['created'][:19].replace('T',' '),path)
        self.case=QComboBox();self.case.addItem('煤剥混合','mixed');self.case.addItem('全剥离','spoil')
        self.rerun_group=QComboBox()
        for key,name in RERUN_GROUPS.items():self.rerun_group.addItem(name,key)
        self.road=QComboBox()
        self.road.addItem('普通双向道路','ordinary');self.road.addItem('窄路协调','narrow')
        self.recovery_arm=QComboBox()
        self.recovery_arm.addItem('受料点与换电站停运','fault')
        self.recovery_arm.addItem('无故障对照','normal')
        self.shade=QComboBox()
        for name,key in (('按运量着色','tonnes'),('按单位费用着色','cost'),('按审计着色','audit')):
            self.shade.addItem(name,key)
        controls.addWidget(QLabel('数据来源'));controls.addWidget(self.source,2)
        controls.addWidget(self.case);controls.addWidget(self.road);controls.addWidget(self.recovery_arm);controls.addWidget(self.shade)
        controls.insertWidget(2,self.rerun_group,1)
        self.note=legend('');layout.addWidget(self.note)
        self.decision_controls=QHBoxLayout();layout.addLayout(self.decision_controls)
        self.goal_text=legend('');self.decision_controls.addWidget(self.goal_text,1)
        self.goal_button=QPushButton('调整比较目标');self.goal_button.clicked.connect(self.edit_goals);self.decision_controls.addWidget(self.goal_button)
        self.goals_only=QCheckBox('仅三项达标');self.audit_only=QCheckBox('仅审计全通过')
        for flag in (self.goals_only,self.audit_only):
            flag.toggled.connect(self.refresh);self.decision_controls.addWidget(flag)
        self.recommendation=legend('');self.recommendation.setStyleSheet('background:#edf7f3;border:1px solid #c6e3d9;border-radius:6px;padding:7px;color:#176251')
        layout.addWidget(self.recommendation)
        self.matrix=table([]);layout.addWidget(self.matrix,2)
        self.matrix.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        selection=QHBoxLayout();layout.addLayout(selection)
        self.cell_caption=legend('');selection.addWidget(self.cell_caption,1)
        self.detail_button=QPushButton('设施与增容详情');self.detail_button.clicked.connect(self.open_capacity);selection.addWidget(self.detail_button)
        self.seeds=table(self.archive_headers)
        self.seeds.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.seeds,3)
        self.shift_cost=legend('')
        self.shift_cost.setStyleSheet('background:#edf3f9;color:#214968;padding:6px')
        layout.addWidget(self.shift_cost)
        replay_footer=QHBoxLayout();layout.addLayout(replay_footer)
        self.replay_hint=legend('选择逐班记录，查询对应回放。');replay_footer.addWidget(self.replay_hint,1)
        self.replay_buttons=[QPushButton('打开本次回放'),QPushButton('回放新方法')]
        for i,button in enumerate(self.replay_buttons):
            button.clicked.connect(lambda checked=False,side=i:self.window.guarded(lambda:self.open_replay(side)))
            replay_footer.addWidget(button)
        self.source.currentIndexChanged.connect(self.refresh)
        self.rerun_group.currentIndexChanged.connect(self.refresh)
        self.case.currentIndexChanged.connect(self.refresh)
        self.road.currentIndexChanged.connect(self.refresh)
        self.recovery_arm.currentIndexChanged.connect(self.refresh)
        self.shade.currentIndexChanged.connect(self.refresh)
        self.matrix.currentCellChanged.connect(self.inspect_cell)
        self.seeds.currentCellChanged.connect(self.replay_selection)
        self.seeds.cellDoubleClicked.connect(
            lambda *_:self.window.guarded(lambda:self.open_replay(0)) if self.showing_rerun and self.replay_buttons[0].isEnabled() else None)
        footer=QHBoxLayout();layout.addLayout(footer)
        self.charts_button=QPushButton('查看方案图表');self.charts_button.setProperty('primary',True)
        self.charts_button.clicked.connect(self.open_charts);footer.addWidget(self.charts_button)
        close=QPushButton('关闭');close.clicked.connect(self.close);footer.addWidget(close,1)
        self.refresh()

    def edit_goals(self):
        dialog=QDialog(self);dialog.setWindowTitle('调整比较目标');form=QFormLayout(dialog)
        form.addRow(legend('这三个目标只用于当前比较，已保存批次与运行结果保持原样。'))
        fields={}
        for key,caption in zip(GOALS,('总运量','采煤量','剥离量')):
            field=QDoubleSpinBox();field.setRange(0,1e9);field.setDecimals(1);field.setSuffix(' t')
            field.setSpecialValueText('未设置');field.setValue(self.targets.get(key,0));form.addRow(caption,field);fields[key]=field
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('应用目标')
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);form.addRow(buttons)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.goal_overrides[self.source.currentData()]={key:f.value() for key,f in fields.items() if f.value()>0}
            self.refresh()

    def open_capacity(self):
        row=self.grid.get((self.matrix.currentRow(),self.matrix.currentColumn()))
        if not row:return None
        if getattr(self,'capacity_dialog',None):self.capacity_dialog.deleteLater()
        self.capacity_dialog=CapacityDetails(self,row,self.all_cells,self.facility_names)
        self.capacity_dialog.show()
        return self.capacity_dialog

    def open_charts(self):
        if getattr(self,'charts',None):self.charts.deleteLater()
        self.charts=MatrixCharts(self)
        self.charts.show()
        return self.charts

    def replay_selection(self,*_):
        row=self.seeds.currentRow()
        entries=self.visible_entries[row] if 0<=row<len(self.visible_entries) else ()
        if self.showing_rerun and entries:
            from ui import COST_NAMES
            entry=entries[0]
            amounts='　'.join(f'{COST_NAMES.get(k,k)} {numeric(v,2)}' for k,v in entry.get('components',{}).items())
            self.shift_cost.setText(f'种子 {entry["seed"]} · 逐班费用分项　{amounts}' if amounts else '该班次未列出费用分项。')
        else:
            self.shift_cost.clear()
        self.replay_links=tuple(self.reruns.find(entry) if self.showing_rerun else
                                self.replay_library.find(entry) if self.replay_library else None for entry in entries)
        available=[]
        for i,button in enumerate(self.replay_buttons):
            button.setVisible(i==0 or self.showing_validation)
            link=self.replay_links[i] if i<len(self.replay_links) else None
            label=('回放对照','回放新方法')[i] if self.showing_validation else '打开本次回放'
            button.setText(('切换项目并'+label) if link and not self.showing_rerun and link.project!=self.project.file else label)
            button.setEnabled(link is not None and self.window.process is None)
            if link and self.showing_rerun:
                available.append(f'工作台重跑 · 种子 {link["seed"]}')
                button.setToolTip('打开该班次的原始执行回放')
            elif link:
                available.append(f'{link.result.get("display_method","SS-AMBC")} · r{link.result.get("mine_revision",0):04d}')
                button.setToolTip(link.project_name+' · '+str(link.result['parameters']['seed']))
            else:
                button.setToolTip('该行暂无可在当前版本打开的回放')
        if available:
            self.replay_hint.setText('可回放 · '+' / '.join(available))
        elif entries:
            self.replay_hint.setText('当前仅显示归档汇总，暂无兼容回放。' if any(entry['tonnes'] is not None for entry in entries) else '该班次尚无结果。')
        else:
            self.replay_hint.setText('选择逐班记录，查询对应回放。')

    def open_replay(self,side):
        link=self.replay_links[side]
        if self.showing_rerun:
            cell=self.grid[self.matrix.currentRow(),self.matrix.currentColumn()]
            self.window.open_rerun_replay(self.reruns.replay(link,cell['label']))
        else:
            link.verify()
            self.window.open_saved_replay(link.project,link.result['run_id'],link.result['replay_sha256'])
        self.accept()

    def refresh(self,*_):
        current=getattr(self,'grid',{}).get((self.matrix.currentRow(),self.matrix.currentColumn()))
        source=self.source.currentData()
        self.showing_rerun=source=='rerun'
        group=self.rerun_group.currentData()
        stress=source=='narrow_stress'
        self.showing_validation=source=='eta_validation'
        self.showing_recovery=source=='recovery'
        self.showing_traffic=source in ('traffic','narrow_stress','eta_validation','recovery')
        self.showing_narrow=stress or (source=='traffic' and self.road.currentData()=='narrow')
        self.showing_ordinary=source=='traffic' and self.road.currentData()=='ordinary'
        case_select=source=='v12' or (self.showing_rerun and group=='resource')
        self.case.setVisible(case_select or not (self.showing_traffic or self.showing_rerun))
        self.case.setEnabled(case_select)
        self.rerun_group.setVisible(self.showing_rerun)
        self.shift_cost.setVisible(self.showing_rerun)
        self.road.setVisible(source=='traffic')
        self.recovery_arm.setVisible(self.showing_recovery)
        self.shade.setVisible(not self.showing_validation)
        self.decision_enabled=not self.showing_traffic
        for control in (self.goal_text,self.goal_button,self.goals_only,self.audit_only,self.recommendation,self.detail_button):
            control.setVisible(self.decision_enabled)
        # Rerun snapshots record executed fees and production; resource inventories are in the associated replay.
        self.detail_button.setVisible(self.decision_enabled and not self.showing_rerun)
        headers=self.traffic_headers if self.showing_traffic else self.decision_headers
        if self.showing_narrow:headers=headers+self.narrow_headers
        elif self.showing_ordinary:headers=headers+self.ordinary_headers
        elif self.showing_validation:headers=self.validation_headers
        elif self.showing_recovery:headers=self.recovery_headers
        elif self.showing_rerun:headers=self.rerun_headers
        self.seeds.setColumnCount(len(headers))
        self.seeds.setHorizontalHeaderLabels(headers)
        costs=self.project.meta.get('costs',{}) if self.project else {}
        targets=self.project.meta.get('targets',{}) if self.project else {}
        self.facility_names={}
        if self.showing_rerun:
            cells=self.reruns.cells(group,self.case.currentData())
            costs=self.reruns.costs;targets=self.reruns.targets
            note=('按重跑批次费率查看费用。' if group!='local_traffic' else '每列对应独立的交通算例。')
            if cells and not all(r['target_scope'] for r in cells):
                note+='新目标适用于煤剥混合 21 小时班次，本组保留数值对照。'
        elif source=='v12':
            cells=[r for r in self.archive['cells'] if r['case']==self.case.currentData()]
            if costs:
                cells=[price_cell(cell,costs) for cell in cells]
                note='V12 扩容归档 · 1,260 min · 20 个共同种子 · 历史 100 t/趟口径。费用用当前项目已保存费率和原运行用量回算。'
            else:
                note=self.archive['basis']+' '+self.archive['scope']+' 当前项目未设置计费参数。'
        elif self.showing_validation:
            cells=traffic_cells(self.validation_archive,'ordinary',{},{})
            methods={cell['label']:cell for cell in cells}
            if set(methods)!={CONTROL_LABEL,LABEL}:
                raise ValueError('五种子验证归档缺少方法列')
            control,eta=(methods[method] for method in (CONTROL_LABEL,LABEL))
            left,right=([entry['seed'] for entry in cell['entries']] for cell in (control,eta))
            if left!=right or left!=self.validation_archive['seeds'] or len(set(left))!=5:
                raise ValueError('五种子验证归档的配对关系不一致')
            self.validation_pairs=list(zip(control['entries'],eta['entries']))
            note=('煤剥混合 · 普通双向道路 · 无故障 · 1,260 min · 五个验证种子。'
                  '下表按同种子并排读取，箭头左侧为选择性等待＋MCF，右侧为到铲预测与车流 MCF。'
                  '总等待含发车和微批等待。')
        elif self.showing_recovery:
            arm=self.recovery_arm.currentData()
            costs=self.project.meta.get('costs',{}) if self.project else {}
            targets=self.project.meta.get('targets',{}) if self.project else {}
            cells=traffic_cells(self.recovery_archive,arm,costs,targets)
            note=('煤剥混合 · 100 / 10 / 5 / 5 · 1,260 min · 20 个既有配对种子。'
                  '受料点 FAC_021（145–180 min）和换电站 FAC_027（347–374 min）按归档时段停运。'
                  '总等待含装载、卸载、换电排队与调度滞留。费用按当前项目已填费率回算。'
                  if arm=='fault' else
                  '同一扩展矿区的无故障对照。两套复运策略未触发时沿用原 SS-AMBC，归档只列两条实际执行的对照策略。'
                  '总等待含装载、卸载、换电排队与调度滞留。费用按当前项目已填费率回算。')
        elif self.showing_traffic:
            costs=self.project.meta.get('costs',{}) if self.project else {}
            targets=self.project.meta.get('targets',{}) if self.project else {}
            road='narrow' if stress else self.road.currentData()
            cells=traffic_cells(self.traffic_archive,road,costs,targets,stress=stress)
            if stress:
                note=('煤剥混合 · 1,260 min · 同一窄路方向感知分流＋MCF策略。'
                      '四个情景使用同一组 4 个独立种子。常态列为本组对照。'
                      '各情景的实际通行时间保持 ±10% 波动。')
            else:
                note='煤剥混合研究 · 1,260 min · 3 个配对种子。'
                if self.showing_ordinary:
                    note+='到铲预测与选择性等待复用这 3 个探索班次。总等待含发车和微批等待。'
            note+='费用按当前项目已保存费率回算，含已填写的里程维护费。逐班核对运量目标。'
            if self.showing_narrow:
                note+='悬停在有记录的总等待数值上可查看重点路段明细。'
            if cost_coverage(costs):
                note+='当前费率有未填项目，单位费用只含已计项目。'
        else:
            campaign=read(source)
            cells=local_cells(self.project,campaign)
            targets=campaign['targets'];costs=campaign['costs']
            mine=read(self.project.model_dir(campaign['mine_revision'])/'mine.json')
            self.facility_names={f['id']:f['label'] for f in mine['facilities']}
            note='本项目单一批次 · 使用批次里的费率。单位费用为已计费用合计除以已完成运量。'
            from vehicle_load import label,PROFILE_KEY
            profiles={row['scenario'].get(PROFILE_KEY) for row in campaign['rows']}
            if len(profiles)==1:
                note+=label({PROFILE_KEY:profiles.pop()})+'。'
            elif profiles:
                note+='该批次包含不同载重口径。'
                cells=[{**row,'cost_ready':False} for row in cells]
        self.targets=self.goal_overrides.get(source,targets) if self.decision_enabled else {}
        self.recommended=[]
        if self.decision_enabled:
            cells=[check_targets(cell,self.targets) for cell in cells]
            eligible=[cell for cell in cells if cell['eligible']]
            if eligible:
                best=min(row['cost'] for row in eligible)
                self.recommended=[row for row in eligible if isclose(row['cost'],best,rel_tol=0,abs_tol=1e-9)]
            self.goal_text.setText('目标 · '+'   '.join(f'{caption} {numeric(self.targets.get(key),0)} t' for key,(_,caption) in GOALS.items()))
            if self.recommended:
                label='、'.join(row['label']+' '+configuration(row['configuration']) for row in self.recommended)
                self.recommendation.setText(f'达标且费用最低 · {label} · {best:,.4f} / t')
            elif len(self.targets)!=len(GOALS):
                self.recommendation.setText('请设置总运量、采煤和剥离三个目标，才能形成达标推荐。')
            elif cost_coverage(costs):
                self.recommendation.setText('计费缺项。仍可筛选达标和审计结果，补齐适用费率后可选最低单位费用。')
            else:
                self.recommendation.setText('当前没有逐班三项达标、全部通过审计且费用可比的方案。')
        self.all_cells=cells
        if self.decision_enabled:
            cells=[row for row in cells if (not self.goals_only.isChecked() or row['goals_pass'])
                   and (not self.audit_only.isChecked() or row['audit_pass'])]
        self.note.setText(note if self.showing_validation else note+(
            ' 点击方案查看逐班费用，双击班次打开回放。' if self.showing_rerun else
            ' 每格的三行依次为总运量、单位费用和完整审计。点击查看逐种子记录。'))
        configs=sorted({tuple(r['configuration']) for r in cells})
        labels=list(dict.fromkeys(r['label'] for r in cells))
        keyed={(tuple(r['configuration']),r['label']):r for r in cells}
        self.grid={(i,j+1):keyed[resources,method] for i,resources in enumerate(configs)
                   for j,method in enumerate(labels) if (resources,method) in keyed}
        self.matrix.blockSignals(True)
        self.matrix.setColumnCount(len(labels)+1)
        self.matrix.setHorizontalHeaderLabels(['算例规模' if self.showing_rerun and group=='local_traffic' else
                                               '车辆／电铲／站／每站名额',*labels])
        from PySide6.QtWidgets import QTableWidgetItem
        self.matrix.setRowCount(len(configs))
        self.matrix.setMinimumHeight(self.matrix.horizontalHeader().sizeHint().height()+72*min(len(configs),3)+5)
        metric='tonnes' if self.showing_validation else self.shade.currentData()
        values=[row[metric] for row in self.grid.values() if metric!='audit' and row[metric] is not None]
        span=(min(values),max(values)) if values else (0,0)
        for i,resources in enumerate(configs):
            self.matrix.setRowHeight(i,72)
            self.matrix.setItem(i,0,QTableWidgetItem(' / '.join(map(str,resources))))
            for j in range(1,len(labels)+1):
                row=self.grid.get((i,j))
                if row:
                    passed,n=row['counts']
                    digits=1 if self.showing_traffic else 0
                    if self.showing_validation:
                        wait=sum(z['diagnostics']['waiting'] for z in row['entries'])/n
                        text=f'班均 {numeric(row["tonnes"],1)} t\n总等待 {numeric(wait,1)} 车·min'
                    else:
                        text=f'{numeric(row["tonnes"],digits)} t\n{numeric(row["cost"],3)} / t'
                    if row in self.recommended:text+='  · 最低费用'
                    checks=f'达标且通过 {row["joint_passes"]}/{n} · 审计 {passed}/{n}' if self.showing_rerun else f'审计 {passed}/{n}'
                    item=QTableWidgetItem(text+'\n'+checks)
                    if row.get('context'):item.setToolTip(row['context'])
                    value=row.get(metric)
                    if row in self.recommended:color='#c8e9dc'
                    elif row.get('coverage',n)<n or passed<n:color='#fbe9db'
                    elif metric=='audit':color='#dff1e9'
                    elif value is None:color='#f2f4f7'
                    else:
                        low,high=span
                        ratio=(value-low)/(high-low) if high>low else .35
                        if metric=='cost':ratio=1-ratio
                        color=QColor.fromHslF(.57,.57,.96-.22*ratio)
                else:item=QTableWidgetItem('未运行');color='#f1f3f6'
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setBackground(QBrush(QColor(color)));self.matrix.setItem(i,j,item)
        self.matrix.blockSignals(False)
        first=next((key for key,row in self.grid.items() if current and (row['configuration'],row['label'])==(current['configuration'],current['label'])),next(iter(self.grid),(-1,-1)))
        if first[0]>=0:self.matrix.setCurrentCell(*first)
        self.charts_button.setEnabled(bool(self.grid))
        self.inspect_cell(*first)

    def inspect_cell(self,row,col,*_):
        if self.showing_validation:
            self.show_validation_pairs()
            return
        value=self.grid.get((row,col))
        self.detail_button.setEnabled(value is not None)
        if value is None:
            self.cell_caption.setText('当前筛选无匹配方案。' if not self.grid else '选择有归档的方案格。')
            self.visible_entries=[];self.fill(self.seeds,[]);self.replay_selection();return
        caption=(value['label']+' · '+' / '.join(map(str,value['configuration']))+
                 f' · 完整审计 {value["counts"][0]}/{value["counts"][1]}')
        if self.decision_enabled:
            n=value['counts'][1]
            caption+=' · 各目标通过 '+ ' / '.join(f'{name} {value["goal_counts"][key]}/{n}' if key in value['goal_counts'] else f'{name}未设' for key,(_,name) in GOALS.items())
        if self.showing_traffic and value['target_count'] is not None:
            caption+=f' · 达标且通过审计 {value["target_count"]}/{value["counts"][1]}'
        if value.get('context'):caption+=' · '+value['context']
        self.cell_caption.setText(caption)
        def audit(flag):return '通过' if flag is True else '未通过' if flag is False else '—'
        if self.showing_rerun:
            rows=[(r['seed'],numeric(r['tonnes'],1),numeric(r['coal'],1),numeric(r['spoil'],1),
                   numeric(r['amount'],2),numeric(r['cost'],4),audit(r['audit']),
                   '达标' if r['meets'] is True else '未达标' if r['meets'] is False else '未齐全')
                  for r in value['entries']]
        elif self.showing_traffic:
            rows=[(r['seed'],numeric(r['tonnes'],1),numeric(r['coal'],1),numeric(r['spoil'],1),
                   numeric(r['arrival_soc'],2),numeric(r['cost'],4),audit(r['audit']),
                   '达标' if r['meets'] is True else '未达标' if r['meets'] is False else '—')
                  for r in value['entries']]
            if self.showing_narrow:
                diagnostics=[r.get('diagnostics') or {} for r in value['entries']]
                rows=[row+(numeric(d.get('waiting'),1),numeric(d.get('home_soc'),2))
                      for row,d in zip(rows,diagnostics)]
            elif self.showing_ordinary or self.showing_recovery:
                diagnostics=[r.get('diagnostics') or {} for r in value['entries']]
                extras=('loading_wait','swap_wait','waiting') if self.showing_recovery else ('loading_wait','waiting')
                rows=[row+tuple(numeric(d.get(key),1) for key in extras)+(numeric(d.get('returned'),0),)
                      for row,d in zip(rows,diagnostics)]
        else:
            rows=[(r['seed'],numeric(r['tonnes'],0),numeric(r['cost'],4),audit(r['audit']),
                   audit(r['physical']),r['violations'] if r['violations'] is not None else '—',
                   numeric(r.get('coal'),1),numeric(r.get('spoil'),1),
                   ('达标' if r['meets'] else '未达标') if r['meets'] is not None else '未齐全')
                  for r in value['entries']]
        self.visible_entries=[(entry,) for entry in value['entries']]
        self.fill(self.seeds,rows);self.replay_selection()
        if self.showing_rerun:
            from ui import COST_NAMES
            for i,r in enumerate(value['entries']):
                details='\n'.join(f'{COST_NAMES.get(key,key)}  {numeric(amount,2)}' for key,amount in r['components'].items())
                self.seeds.item(i,4).setToolTip(details)
                self.seeds.item(i,7).setToolTip('\n'.join(
                    f'{name}：'+('达标' if r['checks'][key] else '未达标')
                    for key,(_,name) in GOALS.items() if key in r['checks']))
            if rows and self.seeds.currentRow()<0:self.seeds.setCurrentCell(0,0)
        if self.showing_narrow:
            for i,details in enumerate(diagnostics):
                road_wait=details.get('road_wait',{})
                if road_wait:
                    hint='重点路段道路延误\n'+'\n'.join(
                        f'{road}  {numeric(delay,1)} 车·min' for road,delay in road_wait.items())
                    self.seeds.item(i,len(self.traffic_headers)).setToolTip(hint)

    def show_validation_pairs(self):
        def metrics(entry):
            details=entry['diagnostics']
            return entry['tonnes'],details['loading_wait'],details['waiting'],details['returned']

        rows,differences=[],[]
        for before,after in self.validation_pairs:
            a,b=metrics(before),metrics(after)
            rows.append((before['seed'],*(f'{numeric(x,d)} → {numeric(y,d)}'
                                          for x,y,d in zip(a,b,(1,1,1,0))),
                         ('通过' if before['audit'] else '未通过')+' → '+
                         ('通过' if after['audit'] else '未通过')))
            differences.append([y-x for x,y in zip(a,b)])
        self.visible_entries=self.validation_pairs
        self.fill(self.seeds,rows);self.replay_selection()
        for row,change in enumerate(differences):
            for col,value in enumerate(change,1):
                self.seeds.item(row,col).setToolTip(f'新方法减对照 {value:+,.1f}')
        averages=[sum(values)/len(values) for values in zip(*differences)]
        self.cell_caption.setText(f'五班平均变化｜总运量 {averages[0]:+,.1f} t　'
                                  f'装载等待 {averages[1]:+,.1f} 车·min　'
                                  f'总等待 {averages[2]:+,.1f} 车·min')
