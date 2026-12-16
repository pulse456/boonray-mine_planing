"""Editable project profile with linked road, speed and energy views."""
from PySide6.QtCore import QLineF, QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from core import read, write
from vehicle_conditions import (DEFAULT, LIMITS, PROFILE_FILE,
                                effective_payload, estimate, load_groups, speed_anchors,
                                validate_profile)
from vehicle_curve_calibration import STATES, SPEED_LABELS, WINDOW_LABELS, has_curve_soc, has_curve_speed
from vehicle_grade_trace_ui import COMMON, CORRECTED, GPS_COLORS, RoadTraceOverlay


LOOKUP_SOURCES = {
    'direct_transfer': '旧路网参数直接迁移',
    'conditional_transfer': '旧路网参数有条件迁移',
    'mixed_transfer': '旧路网参数混合迁移',
    'length_weighted_transfer': '沿对应路段按长度加权迁移',
    'similar_condition_extrapolation': '相似工况外推',
    'similar_condition_fallback': '相似工况回退',
    'grade_speed_fallback': '按接近坡度外推车速',
    'default_speed_fallback': '按配置车速估算',
}

GRADE_SOURCES = {
    'constrained_simulated_not_surveyed': '模拟高程',
    'configured_elevation': '配置高程',
    'assumed_flat': '缺失坡度按平路估算',
    'unknown': '来源未标注',
}

LOAD_LABELS = {'empty':'空载','loaded':'重载'}
POINT_COLORS = {'empty':'#9c3e11','loaded':'#7443a9'}


class LoadPlot(QWidget):
    def __init__(self, title, key, color):
        super().__init__()
        self.setMinimumSize(235,215)
        self.title=title
        self.key=key
        self.color=QColor(color)
        self.rows=[]
        self.marker=None
        self.points=[]

    def show_curve(self, rows, marker, points=()):
        self.rows=rows
        self.marker=marker
        self.points=points
        self.update()

    def paintEvent(self, event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(),QColor('#ffffff'))
        painter.setPen(QColor('#273f56'))
        painter.setFont(QFont('Microsoft YaHei UI',10,QFont.Weight.DemiBold))
        painter.drawText(15,23,self.title)
        if not self.rows:
            painter.drawText(15,60,'选择代表道路')
            return
        has_loaded=any(state=='loaded' for state,*_ in self.points)
        rect=QRectF(56,44,self.width()-(93 if has_loaded else 72),self.height()-85)
        painter.setFont(QFont('Microsoft YaHei UI',9))
        prior=getattr(self,'comparison',[])
        max_load=max((prior or self.rows)[-1]['load_t'],self.rows[-1]['load_t'])
        bounds=[row[self.key] for row in self.rows+prior]+[value for _,_,_,lower,upper in self.points for value in (lower,upper)]
        low,high=min(0.,min(bounds)),max(0.,max(bounds))
        high=max(high,low+1.)
        span=high-low
        if low<0:
            low-=.05*span
        high+=.05*span

        def point(load,value):
            return QPointF(rect.left()+rect.width()*load/max_load,
                           rect.bottom()-rect.height()*(value-low)/(high-low))

        for i in range(5):
            value=low+i/4*(high-low)
            y=point(0.,value).y()
            painter.setPen(QColor('#e4ebf2'))
            painter.drawLine(QLineF(rect.left(),y,rect.right(),y))
            painter.setPen(QColor('#61768a'))
            painter.drawText(QRectF(2,y-9,49,18),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,f'{value:g}' if abs(value)>=100 else f'{value:.1f}')
        for i in range(5):
            f=i/4
            pos=point(max_load*f,low)
            painter.setPen(QColor('#61768a'))
            painter.drawText(QRectF(pos.x()-21,pos.y()+4,42,18),Qt.AlignmentFlag.AlignHCenter,f'{max_load*f:.1f}')
        painter.drawText(QRectF(rect.left(),rect.bottom()+22,rect.width(),17),Qt.AlignmentFlag.AlignHCenter,'载重 / t')
        if low<=0<=high:
            painter.setPen(QPen(QColor('#98aaba'),1,Qt.PenStyle.DashLine))
            zero=point(0.,0.).y()
            painter.drawLine(QLineF(rect.left(),zero,rect.right(),zero))
        if prior:
            painter.setPen(QPen(QColor('#aa661f'),2,Qt.PenStyle.DashLine))
            painter.drawPolyline(QPolygonF([point(r['load_t'],r[self.key]) for r in prior]))
        painter.setPen(QPen(self.color,2.5))
        painter.drawPolyline(QPolygonF([point(row['load_t'],row[self.key]) for row in self.rows]))
        dot=point(self.marker['load_t'],self.marker[self.key])
        painter.setPen(QPen(QColor('white'),1.5));painter.setBrush(self.color)
        painter.drawEllipse(dot,5.5,5.5)
        if has_loaded:
            painter.setPen(QPen(QColor('#c5c5d5'),1,Qt.PenStyle.DotLine))
            x=rect.right()+8
            painter.drawLine(QLineF(x,rect.top(),x,rect.bottom()))
        for state,load,value,lower,upper in self.points:
            x,y=point(load,value).toTuple()
            if state=='loaded':
                x=rect.right()+19
            color=QColor(POINT_COLORS[state])
            painter.setPen(QPen(color,1.5))
            if lower!=upper:
                y0,y1=point(load,lower).y(),point(load,upper).y()
                painter.drawLine(QLineF(x,y0,x,y1))
                painter.drawLine(QLineF(x-3,y0,x+3,y0))
                painter.drawLine(QLineF(x-3,y1,x+3,y1))
            painter.setBrush(color)
            if state=='empty':
                painter.drawRect(QRectF(x-4,y-4,8,8))
            else:
                painter.drawPolygon(QPolygonF([QPointF(x,y-5),QPointF(x+5,y),
                                                QPointF(x,y+5),QPointF(x-5,y)]))


class VehicleConditionsView(QScrollArea):
    def __init__(self, window, map_type, make_table, fill):
        super().__init__()
        self.window=window
        self.fill=fill
        self.identity=None
        self.groups=[]
        self.loading=False
        self.setWidgetResizable(True)
        page=QWidget()
        self.setWidget(page)
        layout=QVBoxLayout(page)
        layout.setContentsMargins(20,16,20,18)
        heading=QLabel('车辆与工况');heading.setProperty('role','title');layout.addWidget(heading)
        layout.addWidget(self.hint('配置车辆属性，选择坡度与速度相近的一组道路，用代表道路查看载重如何影响车速和电量。'))
        profile=QGroupBox('DN145 参数');layout.addWidget(profile)
        form=QGridLayout(profile)
        fields=[('curb_t','整备质量','t'),('payload_t','额定载重','t'),('box_m3','车厢容积','m³'),
                ('battery_kwh','电池容量','kWh'),('speed_kmh','限速','km/h')]
        self.inputs={}
        for col,(key,name,unit) in enumerate(fields):
            edit=QDoubleSpinBox();edit.setRange(*LIMITS[key]);edit.setDecimals(1);edit.setSuffix(' '+unit)
            edit.setValue(DEFAULT[key]);edit.setKeyboardTracking(False)
            edit.valueChanged.connect(self.refresh_curves)
            form.addWidget(QLabel(name),0,col);form.addWidget(edit,1,col)
            self.inputs[key]=edit
        actions=QHBoxLayout()
        reset=QPushButton('恢复 DN145 默认值')
        reset.clicked.connect(lambda:self.set_profile(DEFAULT))
        save=QPushButton('保存工况车辆');save.setProperty('primary',True)
        save.clicked.connect(lambda:self.window.guarded(self.save))
        actions.addWidget(save);actions.addWidget(reset);actions.addStretch()
        form.addLayout(actions,2,0,1,5)
        form.addWidget(self.hint('这些参数用于本页工况测算。运营方案使用各自保存的车辆与模型口径。'),3,0,1,5)
        body=QGroupBox('选择道路与载荷')
        layout.addWidget(body)
        detail=QVBoxLayout(body)
        filters=QGridLayout();detail.addLayout(filters)
        self.cluster=QComboBox();self.cluster.currentIndexChanged.connect(self.select_group)
        self.road=QComboBox();self.road.currentIndexChanged.connect(self.select_road)
        self.material=QComboBox()
        for key,title in ((None,'按额定载重'),('coal','煤 · 0.9 t/m³'),('spoil','剥离物 · 1.8 t/m³')):
            self.material.addItem(title,key)
        self.material.currentIndexChanged.connect(self.refresh_curves)
        self.load=QSpinBox()
        self.load.setRange(0,100)
        self.load.setSuffix(' %')
        self.load.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.load.setAccessibleName('有效载重比例')
        self.load.setValue(50)
        load_control=QWidget()
        load_control.setFocusProxy(self.load)
        load_layout=QHBoxLayout(load_control)
        load_layout.setContentsMargins(0,0,0,0)
        load_layout.setSpacing(4)
        load_layout.addWidget(self.load,1)
        self.load_up=QPushButton('▲')
        self.load_down=QPushButton('▼')
        for button, title, step in ((self.load_up,'提高有效载重比例',self.load.stepUp),
                                    (self.load_down,'降低有效载重比例',self.load.stepDown)):
            button.setAccessibleName(title)
            button.setToolTip(title+' 1 个百分点')
            button.setFixedWidth(34)
            button.setAutoRepeat(True)
            button.clicked.connect(step)
            load_layout.addWidget(button)
        self.load.valueChanged.connect(self.update_load)
        for col,(name,widget) in enumerate((('工况类',self.cluster),('代表道路 · 方向',self.road),
                                          ('货物',self.material),('有效载重比例',load_control))):
            filters.addWidget(QLabel(name),0,col);filters.addWidget(widget,1,col)
            filters.setColumnStretch(col,1)
        self.road_note=self.hint('打开项目以载入道路切片。');detail.addWidget(self.road_note)
        map_filters=QHBoxLayout()
        self.review_road=QComboBox()
        self.review_road.setMinimumContentsLength(20)
        self.review_road.currentIndexChanged.connect(self.select_review_road)
        self.gps_layer=QComboBox()
        for title,value in (('叠加 AB 与 BA','both'),('仅 AB','ab'),('仅 BA','ba'),('隐藏轨迹','off')):
            self.gps_layer.addItem(title,value)
        self.gps_layer.currentIndexChanged.connect(self.refresh_trace)
        map_filters.addWidget(QLabel('轨迹复核道路'))
        map_filters.addWidget(self.review_road)
        map_filters.addWidget(QLabel('地图叠加'))
        map_filters.addWidget(self.gps_layer)
        self.reference=None
        self.compare_button=QPushButton('固定参数对照')
        self.compare_button.clicked.connect(self.freeze_parameters);map_filters.addWidget(self.compare_button)
        locate=QPushButton('查看道路纵断面')
        locate.clicked.connect(lambda:self.window.guarded(self.locate_road));map_filters.addWidget(locate)
        origin=QPushButton('依据与样本')
        origin.clicked.connect(self.source_info);map_filters.addWidget(origin)
        map_filters.addStretch()
        detail.addLayout(map_filters)
        panel=QHBoxLayout();detail.addLayout(panel)
        self.map=map_type();self.map.setMinimumSize(250,215)
        self.map.setFrameShape(QFrame.Shape.StyledPanel)
        self.trace_overlay=RoadTraceOverlay(self.map)
        panel.addWidget(self.map,1)
        self.speed=LoadPlot('估算车速 / km/h','speed_kmh','#225fa0')
        self.energy=LoadPlot('净电量 / kWh·km⁻¹','kwh_km','#08877d')
        panel.addWidget(self.speed,1);panel.addWidget(self.energy,1)
        self.trace_note=self.hint('')
        detail.addWidget(self.trace_note)
        self.legend=QLabel()
        self.legend.setWordWrap(True)
        self.legend.setText('实线：模型估算　 <span style="color:#9c3e11">■</span> 空载观测　 '
                            '<span style="color:#7443a9">◆</span> 重载观测（吨位未知，右侧单列）')
        detail.addWidget(self.legend)
        self.observation=self.hint('');detail.addWidget(self.observation)
        self.measured=self.hint('');detail.addWidget(self.measured)
        self.rows=make_table(['工况码','载重 t','速度 km/h','用时 min','本路段 kWh','kWh/km','SOC 百分点'])
        self.rows.setMinimumHeight(206);detail.addWidget(self.rows)
        detail.addWidget(self.hint('曲线和表格为模型估算。上坡按牵引功率推算车速，净电量逐切片累计。'
                                   '有足够历史记录时对相应载荷状态进行校准。净电量为负表示净回收。'))
        layout.addStretch()

    def freeze_parameters(self):
        self.reference=None if self.reference else (self.profile(),self.material.currentData())
        self.compare_button.setText('清除虚线对照' if self.reference else '固定参数对照')
        self.refresh_curves()

    def locate_road(self):
        r=self.chosen_road()
        if not r:return
        w=self.window;w.tabs.setCurrentIndex(0)
        w.load.setCurrentIndex(1 if self.load.value()==0 else 0)
        w.route_panel.road(r['road'],r['way'])
        w.route_summary.setText(w.route_summary.text()+' · 使用内置空载/重载库，非本页连续载荷曲线')

    def source_info(self):
        from PySide6.QtWidgets import QMessageBox
        if self.chosen_road():
            QMessageBox.information(self,'道路依据与样本','\n\n'.join([self.road_note.text(),self.road_note.toolTip(),self.observation.text(),self.observation.toolTip(),self.measured.text()]))
    def select_review_road(self,*_):
        key=self.review_road.currentData()
        if self.loading or key is None:
            return
        positions=[(r['way']!='ab',i,j) for i,g in enumerate(self.groups)
                   for j,r in enumerate(g['roads']) if r['road']==key]
        if positions:
            _,i,j=min(positions)
            self.cluster.setCurrentIndex(i)
            self.road.setCurrentIndex(j)

    def refresh_trace(self,*_):
        if self.loading:
            return
        road=self.chosen_road()
        key=road['road'] if road else None
        mode=self.gps_layer.currentData()
        self.trace_overlay.show(key,mode)
        entry=self.trace_overlay.entries.get(key)
        if mode=='off':
            self.trace_note.setText('地图轨迹叠加已隐藏。')
        elif not entry:
            self.trace_note.setText('当前路段没有归档的轨迹可叠加。')
        else:
            drawn=self.trace_overlay.drawn_directions
            legend=[f'<span style="color:{GPS_COLORS[way]}">━ {way.upper()} 实车 GPS</span>' for way in drawn]
            if not drawn:
                legend.append('当前方向没有符合筛选的 GPS 轨迹')
            elif len(drawn)==1 and mode=='both':
                legend.append('仅有单向轨迹通过筛选')
            if entry['comparison']:
                legend.append(f'<span style="color:{COMMON}">━ 共同区间</span>')
            if entry['audit']['approved_local']:
                legend.append(f'<span style="color:{CORRECTED}">━ 实际校正范围</span>')
            if self.trace_overlay.junctions[key]:
                legend.append('◆ 路口')
            self.trace_note.setText('　'.join(legend))

    def update_load(self, value):
        self.load_up.setEnabled(value<self.load.maximum())
        self.load_down.setEnabled(value>self.load.minimum())
        self.refresh_curves()

    @staticmethod
    def hint(text):
        label=QLabel(text);label.setWordWrap(True);label.setProperty('role','muted')
        return label

    def profile(self):
        return validate_profile({key:field.value() for key,field in self.inputs.items()})

    def set_profile(self, profile):
        previous=self.loading
        self.loading=True
        for key,val in validate_profile(profile).items():
            self.inputs[key].setValue(val)
        self.loading=previous
        self.refresh_curves()

    def save(self):
        project=self.window.project
        if project is None or self.window.process:
            raise ValueError('请打开项目并等待计算结束，再保存车辆属性。')
        write(project.path(PROFILE_FILE),{'schema':'condition-vehicle.v1','model':'DN145','profile':self.profile()})
        self.window.statusBar().showMessage('车辆属性已保存到当前项目',5000)

    def refresh_project(self):
        project=self.window.project
        if not project:
            return
        identity=(project.file,project.current_revision)
        if self.identity==identity:
            return
        self.reference=None;self.compare_button.setText('固定参数对照')
        self.loading=True
        try:
            if not self.identity or self.identity[0]!=identity[0]:
                path=project.path(PROFILE_FILE)
                self.set_profile(read(path)['profile'] if path.is_file() else DEFAULT)
            self.groups=load_groups(project,self.window.mine)
            self.map.load(self.window.mine)
            self.trace_overlay.load(self.window.mine)
            self.review_road.clear()
            self.review_road.addItem('选择有轨迹复核的道路',None)
            for key in self.trace_overlay.entries:
                self.review_road.addItem(key,key)
            self.review_road.setEnabled(bool(self.trace_overlay.entries))
            self.cluster.clear()
            for group in self.groups:
                self.cluster.addItem(f"{group['code']} · 平均坡度 {group['grade_pct']:+.1f}% · {len(group['roads'])} 个方向",group['code'])
                empty,loaded=group['median_speed_kmh']
                self.cluster.setItemData(self.cluster.count()-1,
                    f"坡度范围 {group['grade_min_pct']:+.2f}% 至 {group['grade_max_pct']:+.2f}%\n"
                    f"分组参考车速中位数：空载 {empty:.1f} / 重载 {loaded:.1f} km/h",
                    Qt.ItemDataRole.ToolTipRole)
            self.identity=identity
        finally:
            self.loading=False
        self.select_group()

    def select_group(self, *_):
        if self.loading:
            return
        self.loading=True
        self.road.clear()
        if self.cluster.currentIndex()>=0:
            group=self.groups[self.cluster.currentIndex()]
            for index,road in enumerate(group['roads']):
                tag=' · GPS/SOC' if has_curve_soc(road) else (' · GPS' if has_curve_speed(road) else ' · 外推')
                self.road.addItem(road['key']+(' · 代表' if index==0 else '')+tag,index)
        self.loading=False
        self.select_road()
        self.cluster.setToolTip(self.cluster.currentData(Qt.ItemDataRole.ToolTipRole) or '')

    def chosen_road(self):
        if self.cluster.currentIndex()<0 or self.road.currentIndex()<0:
            return None
        return self.groups[self.cluster.currentIndex()]['roads'][self.road.currentIndex()]

    def select_road(self, *_):
        if self.loading:
            return
        road=self.chosen_road()
        key=road['road'] if road else None
        reviewed=key in self.trace_overlay.entries
        with QSignalBlocker(self.review_road):
            self.review_road.setCurrentIndex(max(0,self.review_road.findData(key)))
        self.map.path(road['geometry'] if road else [],'#7b91a8' if reviewed else '#e17b25')
        if self.map.route_item:
            rect=self.map.route_item.boundingRect()
            margin=max(20. if reviewed else 55.,rect.width()*.22,rect.height()*.22)
            self.map.fitInView(rect.adjusted(-margin,-margin,margin,margin),Qt.AspectRatioMode.KeepAspectRatio)
            self.map._fit_on_resize=False
        self.refresh_trace()
        self.refresh_curves()

    def refresh_curves(self, *_):
        if self.loading:
            return
        road=self.chosen_road()
        if not road:
            self.road_note.setText('当前地图暂无可通行道路。' if self.identity else '打开项目以载入道路切片。')
            self.observation.clear();self.measured.clear()
            self.speed.show_curve([],None);self.energy.show_curve([],None);self.fill(self.rows,[])
            return
        profile=self.profile()
        cap=effective_payload(profile,self.material.currentData())
        ratio=self.load.value()
        marker=estimate(road,profile,cap*ratio/100)
        curve=[estimate(road,profile,cap*i/40) for i in range(41)]
        speeds=[];energies=[];observations=[]
        for i,state in enumerate(STATES):
            cell=road['curve_observed'][state]
            velocity=cell['speed']
            energy=cell['soc']
            if not (velocity or energy):
                continue
            load=i*cap
            note=LOAD_LABELS[state]
            if velocity:
                q1,mid,q3=velocity['q']
                speeds.append((state,load,mid,q1,q3))
                note+=f" {mid:.1f} km/h（{velocity['n']} 段 / {velocity['days']} 天）"
            if energy:
                rate=1000*energy['drop_pp']/energy['metres']
                # Keep the reference conversion independent of editable model capacity.
                kwh=rate*DEFAULT['battery_kwh']/100
                energies.append((state,load,kwh,kwh,kwh))
                note+=f"，SOC {rate:+.2f} 百分点/km（{energy['metres']/1000:.1f} km）"
            else:
                note+='，SOC 样本不足'
            observations.append(note)
        prior=[]
        if self.reference:
            ref,material=self.reference
            prior=[estimate(road,ref,effective_payload(ref,material)*i/40) for i in range(41)]
            self.compare_button.setToolTip('棕色虚线为固定参数，按相同道路与吨位轴展示。'+str(ref))
        self.speed.comparison=prior;self.energy.comparison=prior
        self.speed.show_curve(curve,marker,speeds)
        self.energy.show_curve(curve,marker,energies)
        self.speed.setToolTip('实车方点和菱点为速度中位数，竖线为四分位区间。')
        self.energy.setToolTip(f"实车点按累计净 SOC 降幅及 {DEFAULT['battery_kwh']:.0f} kWh 参考容量换算，包含净回收。")
        code=self.cluster.currentData()
        grades='、'.join(GRADE_SOURCES.get(source,source) for source in road['grade_sources'])
        evidence=road['grade_evidence']
        overlap=road['grade_overlap']
        if overlap:
            start,end=overlap['interval_m']
            slope=f"平均坡度 {road['grade_pct']:+.2f}%（局部 GPS，地图 {road['map_grade_pct']:+.2f}%）"
        elif road['gps_grade_used']:
            slope=f"坡度 {road['grade_pct']:+.2f}%（GPS 同区间估计，地图 {road['map_grade_pct']:+.2f}%）"
        else:
            slope=f"坡度 {road['grade_pct']:+.2f}%（{grades}）"
            if evidence:
                slope+=f" · GPS 候选 {road['gps_grade_pct']:+.2f}%"
        self.road_note.setToolTip('暂无可用的同路段 GPS 高程通过记录。')
        if evidence:
            common=evidence.get('common_station',{})
            counts=common.get('directions',{})
            note=f"候选高程来自 {evidence['n']} 段，{evidence['days']} 天，{evidence['vehicles']} 辆车。"
            if common:
                note+=f"路段中央 25%–75% 同区间覆盖：AB {counts.get('ab',{}).get('n',0)} 段，BA {counts.get('ba',{}).get('n',0)} 段。"
                gap=common.get('direction_gap_pp')
                if gap is not None:
                    note+=f"统一方向后的坡度中位数差 {gap:.2f} 个百分点。"
            self.road_note.setToolTip(note)
        if overlap:
            directions=overlap['directions']
            self.road_note.setToolTip(
                f"沿 AB 里程 {start:g}–{end:g} m 采用 GPS 坡度 {road['gps_grade_pct']:+.2f}%"
                f"（当前行驶方向），其余区间按地图坡度估算。双向有效片段 AB {directions['ab']['n']} 段、"
                f"BA {directions['ba']['n']} 段，方向间差 {overlap['direction_gap_pp']:.2f} 个百分点。")
        self.road_note.setText(f"r{self.identity[1]:04d} · {road['key']} · {slope} · "
            f"长度 {road['length_m']:,.0f} m   |   {code}-L{ratio:03.0f}：{marker['load_t']:.1f} t，"
            f"{marker['speed_kmh']:.1f} km/h，{marker['energy_kwh']:+.2f} kWh")
        _,calibrated=speed_anchors(road)
        _,energy_states=road['energy_adjustment']
        sources='、'.join(LOOKUP_SOURCES.get(source,source) for source in road['sources'])
        method='车速采用情景参考'
        if calibrated:
            method='历史车速锚点：'+'、'.join(LOAD_LABELS[s] for s in calibrated)
        elif any(ref['source']=='peer' for ref in road['group_speed']):
            method='车速按相近历史工况估算'
        if energy_states:
            method+=' · 历史 SOC 修正：'+'、'.join(LOAD_LABELS[s] for s in energy_states)
        self.observation.setText(f'{road["way"].upper()} 方向 · {method}')
        details=[]
        for state,ref in zip(STATES,road['group_speed']):
            cell=road['curve_observed'][state]
            line=f"{LOAD_LABELS[state]} {ref['kmh']:.1f} km/h · {SPEED_LABELS[ref['source']]}"
            if cell['speed']:
                line+=f"（{WINDOW_LABELS[cell['speed']['window']]}）"
            if cell['soc']:
                line+=f" · SOC {WINDOW_LABELS[cell['soc']['window']]}"
                if confirmed:=cell['soc'].get('confirmed_window'):
                    line+=f"（{WINDOW_LABELS[confirmed]}核对通过）"
            details.append(line)
        self.observation.setToolTip('\n'.join(details)+f'\n切片来源：{sources}')
        self.legend.setText('实线：模型估算　 <span style="color:#9c3e11">■</span> 空载观测　 '
                            '<span style="color:#7443a9">◆</span> 重载观测（吨位未知，右侧单列）'
                            + (f"　｜　电量点按 {DEFAULT['battery_kwh']:.0f} kWh 参考容量换算" if energies else ''))
        self.measured.setText('　｜　'.join(observations) if observations else '外推路段 · 当前方向无匹配的实车观测')
        rows=[]
        for pct in sorted({0,25,50,75,100,int(ratio)}):
            est=estimate(road,profile,cap*pct/100)
            rows.append((f'{code}-L{pct:03}',f"{est['load_t']:.1f}",f"{est['speed_kmh']:.1f}",f"{est['travel_min']:.2f}",
                         f"{est['energy_kwh']:+.2f}",f"{est['kwh_km']:+.2f}",f"{est['soc_pp']:+.2f}"))
        self.fill(self.rows,rows)
