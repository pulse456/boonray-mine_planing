"""Native road/node/facility editor. Draft actions never touch published versions."""
from copy import deepcopy
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QSplitter,QTabWidget,
    QLabel,QComboBox,QLineEdit,QPlainTextEdit,QPushButton,QDoubleSpinBox,QCheckBox,QInputDialog,QScrollArea,QHeaderView)
from core import read
from mine_editor import source_for,save_draft,point_at,cut,length,lonlat
from road_traffic import MODES, policy as traffic_policy
from ui import MapView,KINDS,table,fill

class MineEditor(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.source=None;self.undo_stack=[];self.redo_stack=[];self.pick_mode=None
        layout=QVBoxLayout(self);top=QHBoxLayout();self.version=QComboBox();top.addWidget(QLabel('已发布版本'));top.addWidget(self.version,1)
        self.buttons=[]
        self.button(top,'切换版本',self.switch_revision);self.button(top,'从当前版本新建草稿',self.reset_draft);self.button(top,'撤销',self.undo);self.button(top,'重做',self.redo)
        layout.addLayout(top)
        self.summary=QLabel('打开项目后编辑道路与设施，检查通过后发布新版本。');self.summary.setWordWrap(True);layout.addWidget(self.summary)
        split=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(split,1)
        left=QWidget();ll=QVBoxLayout(left);self.map=MapView();self.map.selected.connect(self.map_selected);self.map.picked.connect(self.map_picked);ll.addWidget(self.map,2)
        self.issues=table(['类别','对象','说明']);ll.addWidget(self.issues,1);split.addWidget(left)
        self.issues.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
        self.issues.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        forms=QTabWidget();split.addWidget(forms);split.setSizes([620,390]);self.forms=forms
        self.node_form(forms);self.road_form(forms);self.facility_form(forms)
        forms.currentChanged.connect(self.highlight_traffic_road)
        row=QHBoxLayout();self.note=QLineEdit();self.note.setPlaceholderText('本次版本修改说明');row.addWidget(self.note,1)
        self.button(row,'保存草稿',self.save);self.button(row,'检查连通性与迁移',self.check);self.button(row,'发布新版本',self.publish);layout.addLayout(row)

    def button(self,layout,label,fn):
        b=QPushButton(label);b.clicked.connect(lambda:self.window.guarded(fn));layout.addWidget(b);self.buttons.append(b);return b

    def spin(self,low=-1000000,high=1000000,decimals=3):
        s=QDoubleSpinBox();s.setRange(low,high);s.setDecimals(decimals);return s

    def add_form_tab(self,tabs,page,title):
        for form in page.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);scroll.setWidget(page);tabs.addTab(scroll,title)

    def node_form(self,tabs):
        page=QWidget();lay=QVBoxLayout(page);form=QFormLayout();lay.addLayout(form)
        self.nodes=QComboBox();self.nodes.currentIndexChanged.connect(self.load_node);form.addRow('选择节点',self.nodes)
        self.node_id=QLineEdit();self.node_x=self.spin();self.node_y=self.spin()
        for label,c in [('节点ID',self.node_id),('X 米',self.node_x),('Y 米',self.node_y)]:form.addRow(label,c)
        row=QHBoxLayout();self.button(row,'新增节点',lambda:self.node_apply(True));self.button(row,'应用坐标',lambda:self.node_apply(False));lay.addLayout(row)
        self.button(lay,'在地图上取节点坐标',lambda:self.start_pick('node'))
        self.merge_target=QComboBox();form2=QFormLayout();form2.addRow('连接到已有节点',self.merge_target);lay.addLayout(form2)
        self.button(lay,'合并所选节点连接',self.merge_nodes)
        self.button(lay,'删除无引用节点',self.delete_node)
        note=QLabel('连接依据节点ID。修改坐标同步更新引用道路的端点。几何相交不会自动连通；需要同一节点时显式合并。');note.setWordWrap(True);lay.addWidget(note);lay.addStretch();self.add_form_tab(tabs,page,'节点连接')

    def road_form(self,tabs):
        page=QWidget();lay=QVBoxLayout(page);form=QFormLayout();lay.addLayout(form)
        self.roads=QComboBox();self.roads.currentIndexChanged.connect(self.load_road);form.addRow('选择道路',self.roads)
        self.traffic_mode=QComboBox()
        for key,label in MODES.items():self.traffic_mode.addItem(label,key)
        self.traffic_width=QLineEdit();self.traffic_width.setPlaceholderText('未测可留空')
        self.passing_speed=self.spin(1,45,1);self.passing_speed.setValue(15)
        self.traffic_start=self.spin(0,100,2);self.traffic_end=self.spin(0,100,2);self.traffic_end.setValue(100)
        interval=QHBoxLayout();interval.addWidget(self.traffic_start);interval.addWidget(QLabel('至'));interval.addWidget(self.traffic_end)
        for label,control in [('会车与放行方式',self.traffic_mode),('有效通行宽度 m',self.traffic_width),
                              ('会车限速 km/h',self.passing_speed),('受限区间 %（沿起点→终点）',interval)]:
            form.addRow(label,control)
        self.traffic_mode.currentIndexChanged.connect(self.update_traffic_controls)
        self.update_traffic_controls()
        applier=QHBoxLayout()
        self.button(applier,'应用通行属性',self.apply_traffic_attributes)
        form.addRow(applier)
        self.road_id=QLineEdit();self.road_from=QComboBox();self.road_to=QComboBox();self.direction=QComboBox()
        for key,label in [('both','双向'),('ab','起点→终点'),('ba','终点→起点'),('closed','关闭')]:self.direction.addItem(label,key)
        self.donor=QComboBox();self.reverse=QCheckBox('参数对应方向反转');self.z_start=QLineEdit();self.z_end=QLineEdit()
        for label,c in [('道路ID',self.road_id),('起始节点',self.road_from),('终止节点',self.road_to),('通行方向',self.direction),
                        ('参数来源道路',self.donor),('起点高程 m（可空）',self.z_start),('终点高程 m（可空）',self.z_end)]:form.addRow(label,c)
        form.addRow(self.reverse)
        lay.addWidget(QLabel('中间折点 [[X,Y], ...]，单位米，不含首末点'))
        self.points=QPlainTextEdit();self.points.setMaximumHeight(90);lay.addWidget(self.points)
        self.button(lay,'地图追加中间点',lambda:self.start_pick('road'))
        row=QHBoxLayout();self.button(row,'新增道路',lambda:self.road_apply(True));self.button(row,'应用修改',lambda:self.road_apply(False));self.button(row,'删除道路',self.delete_road);lay.addLayout(row)
        tip=QLabel('已有道路优先积分复用旧切片参数。新增道路可指定参照道路，留空则按车型、载荷和坡度回退。新增与变更均为情景估算。');tip.setWordWrap(True);lay.addWidget(tip);lay.addStretch();self.add_form_tab(tabs,page,'道路')

    def update_traffic_controls(self,*_):
        mode=self.traffic_mode.currentData()
        self.passing_speed.setEnabled(mode=='passing')
        self.traffic_start.setEnabled(mode!='ordinary');self.traffic_end.setEnabled(mode!='ordinary')

    def road_traffic_values(self,direction):
        values={'mode':self.traffic_mode.currentData(),
                'width_m':float(self.traffic_width.text()) if self.traffic_width.text().strip() else None,
                'start_fraction':self.traffic_start.value()/100,'end_fraction':self.traffic_end.value()/100,
                'passing_speed_kmh':self.passing_speed.value()}
        if values['mode']=='ordinary':
            values.update(start_fraction=0,end_fraction=1)
        return traffic_policy({'direction':direction,'traffic':values})

    def apply_traffic_attributes(self):
        road=self.find('roads',self.roads.currentData())
        if not road:raise ValueError('请先选择已有道路')
        values=self.road_traffic_values(road['direction'])
        self.remember();road['traffic']=values;self.finish_change()

    def facility_form(self,tabs):
        page=QWidget();lay=QVBoxLayout(page);form=QFormLayout();lay.addLayout(form)
        self.facilities=QComboBox();self.facilities.currentIndexChanged.connect(self.load_facility);form.addRow('选择设施',self.facilities)
        self.fac_id=QLineEdit();self.fac_label=QLineEdit();self.fac_kind=QComboBox()
        for key,label in KINDS.items():self.fac_kind.addItem(label,key)
        self.fac_x=self.spin();self.fac_y=self.spin();self.fac_access=QComboBox();self.fac_fraction=self.spin(0,1,6);self.loading=self.spin(.01,120,3);self.loading.setValue(5)
        self.empty_factor=self.spin(.01,10,4);self.loaded_factor=self.spin(.01,10,4);self.empty_factor.setValue(1);self.loaded_factor.setValue(1)
        for label,c in [('设施ID',self.fac_id),('名称',self.fac_label),('设施类型',self.fac_kind),('X 米',self.fac_x),('Y 米',self.fac_y),
                        ('接入道路',self.fac_access),('接入比例 0—1',self.fac_fraction),('电铲装载基准 min',self.loading),
                        ('电铲空载倍率（配置）',self.empty_factor),('电铲重载倍率（配置）',self.loaded_factor)]:form.addRow(label,c)
        self.button(lay,'在地图上取设施位置',lambda:self.start_pick('facility'))
        self.button(lay,'投影到指定道路（计算接入比例）',self.project_facility)
        self.button(lay,'位置对齐接入点',self.align_facility)
        row=QHBoxLayout();self.button(row,'新增设施',lambda:self.facility_apply(True));self.button(row,'应用修改',lambda:self.facility_apply(False));self.button(row,'删除设施',self.delete_facility);lay.addLayout(row)
        tip=QLabel('移动显示位置与调整道路接入分开。设施距指定接入点超过100 m将阻止发布。新增电铲负荷倍率默认1，并明确标为配置假设。');tip.setWordWrap(True);lay.addWidget(tip);lay.addStretch();self.add_form_tab(tabs,page,'设施')

    def refresh(self):
        if not self.window.project:return
        self.source=source_for(self.window.project);self.undo_stack=[];self.redo_stack=[]
        self.version.clear();p=self.window.project;revs={'0':{'note':'原始冻结模型'},**p.meta.get('mine_revisions',{})}
        for n,r in sorted(revs.items(),key=lambda x:int(x[0])):self.version.addItem(f'r{int(n):04d} · {r["note"]}',int(n))
        self.version.setCurrentIndex(self.version.findData(p.current_revision));self.update_controls()

    def remember(self):
        if self.source is None:raise ValueError('请先打开项目')
        self.undo_stack.append(deepcopy(self.source));self.undo_stack=self.undo_stack[-30:];self.redo_stack=[]

    def update_controls(self):
        s=self.source
        if s is None:return
        for combo,rows,field in [(self.nodes,s['nodes'],'id'),(self.merge_target,s['nodes'],'id'),(self.road_from,s['nodes'],'id'),(self.road_to,s['nodes'],'id'),
                                 (self.roads,s['roads'],'id'),(self.fac_access,s['roads'],'id'),(self.facilities,s['facilities'],'id')]:
            current=combo.currentData();combo.blockSignals(True);combo.clear()
            for row in rows:combo.addItem(row.get('label',row[field])+' / '+row[field] if 'label' in row else row[field],row[field])
            if combo.findData(current)>=0:combo.setCurrentIndex(combo.findData(current))
            combo.blockSignals(False)
        current=self.donor.currentData();self.donor.clear();self.donor.addItem('按相似工况回退',None)
        for r in read(self.window.project.model_dir(0)/'mine.json')['roads']:self.donor.addItem(r['id'],r['id'])
        if self.donor.findData(current)>=0:self.donor.setCurrentIndex(self.donor.findData(current))
        self.load_node();self.load_road();self.load_facility();self.preview()
        self.summary.setText(f'当前运行版本 r{self.window.project.current_revision:04d}　草稿：{len(s["roads"])}条道路、{len(s["facilities"])}个设施。草稿修改不影响已发布模型和历史结果。')

    def find(self,kind,identity):return next((r for r in self.source[kind] if r['id']==identity),None)

    def load_node(self,*_):
        if self.source is None:return
        r=self.find('nodes',self.nodes.currentData())
        if r:self.node_id.setText(r['id']);self.node_x.setValue(r['xy'][0]);self.node_y.setValue(r['xy'][1])

    def load_road(self,*_):
        if self.source is None:return
        r=self.find('roads',self.roads.currentData())
        if not r:return
        import json
        self.road_id.setText(r['id']);self.road_from.setCurrentIndex(self.road_from.findData(r['from']));self.road_to.setCurrentIndex(self.road_to.findData(r['to']))
        self.direction.setCurrentIndex(self.direction.findData(r['direction']));self.donor.setCurrentIndex(max(0,self.donor.findData(r.get('parameter_donor_road_id'))))
        p=traffic_policy(r);self.traffic_mode.setCurrentIndex(self.traffic_mode.findData(p['mode']))
        self.traffic_width.setText('' if p['width_m'] is None else f'{p["width_m"]:g}')
        self.passing_speed.setValue(p['passing_speed_kmh'] or 15)
        self.traffic_start.setValue(p['start_fraction']*100);self.traffic_end.setValue(p['end_fraction']*100)
        self.reverse.setChecked(r.get('donor_start_fraction',0)>r.get('donor_end_fraction',1));self.points.setPlainText(json.dumps(r['points_m'][1:-1]))
        self.z_start.setText('' if r.get('z_start_m') is None else str(r['z_start_m']));self.z_end.setText('' if r.get('z_end_m') is None else str(r['z_end_m']))
        self.highlight_traffic_road()

    def highlight_traffic_road(self,*_):
        if self.map.mine is None or self.source is None:return
        road=self.find('roads',self.roads.currentData()) if self.forms.currentIndex()==1 else None
        if not road:
            self.map.path([])
            return
        p=traffic_policy(road)
        points=cut(road['points_m'],p['start_fraction'],p['end_fraction'])
        self.map.path([lonlat(point,self.source['metadata']) for point in points],
                      {'passing':'#128778','single':'#b96b23','ordinary':'#367fb0'}[p['mode']])

    def load_facility(self,*_):
        if self.source is None:return
        f=self.find('facilities',self.facilities.currentData())
        if not f:return
        self.fac_id.setText(f['id']);self.fac_label.setText(f['label']);self.fac_kind.setCurrentIndex(self.fac_kind.findData(f['type']))
        self.fac_x.setValue(f['xy'][0]);self.fac_y.setValue(f['xy'][1]);self.fac_access.setCurrentIndex(self.fac_access.findData(f['access_road_id']));self.fac_fraction.setValue(f['access_fraction'])
        self.loading.setValue(f.get('operating_profile',{}).get('loading_min',5))
        self.empty_factor.setValue(f.get('operating_profile',{}).get('empty_factor',1));self.loaded_factor.setValue(f.get('operating_profile',{}).get('loaded_factor',1))

    def preview(self):
        source=self.source;roads=source['roads'];facilities=deepcopy(source['facilities'])
        for f in facilities:f.setdefault('label',f['id'])
        model={'metadata':source['metadata'],'facilities':facilities,'segments':[{'segment_id':r['id'],'road_id':r['id'],'points_m':r['points_m'],'direction':r['direction']} for r in roads]}
        self.map.load(model)
        self.highlight_traffic_road()

    def save(self):save_draft(self.window.project,self.source);self.window.log.appendPlainText('矿场草稿已保存，运行版本未改变。')

    def finish_change(self):self.update_controls();self.save()

    def node_apply(self,new):
        identity=self.node_id.text().strip();old=self.nodes.currentData()
        if not identity:raise ValueError('节点ID不能为空')
        if (new or identity!=old) and self.find('nodes',identity):raise ValueError('节点ID已存在')
        if not new and identity!=old:raise ValueError('修改节点时保留ID，调整连接请使用合并功能')
        self.remember();node={'id':identity,'xy':[self.node_x.value(),self.node_y.value()]}
        if new:self.source['nodes'].append(node)
        else:
            self.find('nodes',old).update(node)
            for r in self.source['roads']:
                if r['from']==identity:r['points_m'][0]=node['xy'][:];r.pop('elevation_profile',None)
                if r['to']==identity:r['points_m'][-1]=node['xy'][:];r.pop('elevation_profile',None)
        self.finish_change()

    def merge_nodes(self):
        old=self.nodes.currentData();target=self.merge_target.currentData()
        if old==target:raise ValueError('请指定另一个目标节点')
        self.remember();xy=self.find('nodes',target)['xy']
        for r in self.source['roads']:
            if r['from']==old:r['from']=target;r['points_m'][0]=xy[:];r.pop('elevation_profile',None)
            if r['to']==old:r['to']=target;r['points_m'][-1]=xy[:];r.pop('elevation_profile',None)
        self.source['nodes']=[n for n in self.source['nodes'] if n['id']!=old];self.finish_change()

    def delete_node(self):
        identity=self.nodes.currentData()
        if any(identity in {r['from'],r['to']} for r in self.source['roads']):raise ValueError('节点仍被道路引用，请先调整连接')
        self.remember();self.source['nodes']=[n for n in self.source['nodes'] if n['id']!=identity];self.finish_change()

    def road_apply(self,new):
        import json,math
        identity=self.road_id.text().strip();old=self.roads.currentData()
        if not identity:raise ValueError('道路ID不能为空')
        if new and self.find('roads',identity):raise ValueError('道路ID已存在')
        if not new and identity!=old:raise ValueError('修改道路时保留ID；新道路请使用新增')
        u=self.road_from.currentData();v=self.road_to.currentData()
        middle=json.loads(self.points.toPlainText() or '[]')
        if not isinstance(middle,list) or any(not isinstance(p,list) or len(p)!=2 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in p) for p in middle):raise ValueError('折点应为二维有限坐标数组')
        r={'id':identity,'from':u,'to':v,'points_m':[self.find('nodes',u)['xy'][:]]+middle+[self.find('nodes',v)['xy'][:]],
           'direction':self.direction.currentData(),'parameter_donor_road_id':self.donor.currentData(),
           'donor_start_fraction':1. if self.reverse.isChecked() else 0.,'donor_end_fraction':0. if self.reverse.isChecked() else 1.,
           'z_start_m':float(self.z_start.text()) if self.z_start.text().strip() else None,'z_end_m':float(self.z_end.text()) if self.z_end.text().strip() else None}
        r['traffic']=self.road_traffic_values(r['direction'])
        self.remember()
        if new:self.source['roads'].append(r)
        else:
            previous=self.find('roads',old)
            if any(previous.get(k)!=r[k] for k in ['points_m','z_start_m','z_end_m']):previous.pop('elevation_profile',None)
            previous.update(r)
        self.finish_change()

    def delete_road(self):
        identity=self.roads.currentData()
        if any(f['access_road_id']==identity for f in self.source['facilities']):raise ValueError('道路仍有设施接入，请先调整设施接入或删除设施')
        self.remember();self.source['roads']=[r for r in self.source['roads'] if r['id']!=identity];self.finish_change()

    def facility_apply(self,new):
        identity=self.fac_id.text().strip();old=self.facilities.currentData()
        if not identity:raise ValueError('设施ID不能为空')
        if new and self.find('facilities',identity):raise ValueError('设施ID已存在')
        if not new and identity!=old:raise ValueError('修改设施时保留ID')
        previous=self.find('facilities',old) or {};profile=deepcopy(previous.get('operating_profile',{'loading_min':5.,'empty_factor':1.,'loaded_factor':1.}))
        profile.update(loading_min=self.loading.value(),empty_factor=self.empty_factor.value(),loaded_factor=self.loaded_factor.value())
        f={'id':identity,'label':self.fac_label.text().strip() or identity,'type':self.fac_kind.currentData(),
           'xy':[self.fac_x.value(),self.fac_y.value()],'access_road_id':self.fac_access.currentData(),'access_fraction':self.fac_fraction.value(),
           'operating_profile':profile,'parameter_source':'desktop_scenario_configuration'}
        self.remember()
        if new:self.source['facilities'].append(f)
        else:self.find('facilities',old).update(f)
        self.finish_change()

    def delete_facility(self):
        identity=self.facilities.currentData();self.remember();self.source['facilities']=[f for f in self.source['facilities'] if f['id']!=identity];self.finish_change()

    def start_pick(self,mode):
        if self.source is None:raise ValueError('请先打开项目')
        self.pick_mode=mode;self.map.pick_enabled=True;self.summary.setText('请在地图单击取坐标；取点仅填入表单，点击应用后写入草稿。')

    def map_picked(self,xy):
        import json
        if self.pick_mode=='node':self.node_x.setValue(xy[0]);self.node_y.setValue(xy[1])
        elif self.pick_mode=='facility':self.fac_x.setValue(xy[0]);self.fac_y.setValue(xy[1])
        elif self.pick_mode=='road':
            points=json.loads(self.points.toPlainText() or '[]');points.append([round(x,3) for x in xy]);self.points.setPlainText(json.dumps(points))
        self.map.pick_enabled=False;self.pick_mode=None

    def map_selected(self,value):
        identity=value.get('road_id') if value.get('kind')=='道路切片' else value.get('id')
        combo=self.roads if value.get('kind')=='道路切片' else self.facilities
        if combo.findData(identity)>=0:combo.setCurrentIndex(combo.findData(identity));self.forms.setCurrentIndex(1 if combo is self.roads else 2)

    def project_facility(self):
        r=self.find('roads',self.fac_access.currentData());p=[self.fac_x.value(),self.fac_y.value()];best=None;cursor=0;L=length(r['points_m'])
        for a,b in zip(r['points_m'],r['points_m'][1:]):
            dx,dy=b[0]-a[0],b[1]-a[1];d=math_dist(a,b);t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/max(d*d,1e-12)))
            q=[a[0]+t*dx,a[1]+t*dy];item=(math_dist(p,q),(cursor+t*d)/L)
            if best is None or item<best:best=item
            cursor+=d
        self.fac_fraction.setValue(best[1])

    def align_facility(self):
        r=self.find('roads',self.fac_access.currentData());xy=point_at(r['points_m'],self.fac_fraction.value());self.fac_x.setValue(xy[0]);self.fac_y.setValue(xy[1])

    def undo(self):
        if self.undo_stack:self.redo_stack.append(deepcopy(self.source));self.source=self.undo_stack.pop();self.finish_change()

    def redo(self):
        if self.redo_stack:self.undo_stack.append(deepcopy(self.source));self.source=self.redo_stack.pop();self.finish_change()

    def reset_draft(self):
        from mine_editor import make_source
        p=self.window.project
        if not p:raise ValueError('请先打开项目')
        existing=p.model_dir()/'source.json';self.remember()
        self.source=read(existing) if existing.exists() else make_source(read(p.model_dir()/'mine.json'),p.meta['case']);self.source['_base_revision']=p.current_revision;self.finish_change()

    def switch_revision(self):
        if self.window.process:raise ValueError('请先等待计算结束')
        p=self.window.project;p.select_revision(self.version.currentData());self.window.reload_model();self.summary.setText('运行版本已切换。保存的草稿未被覆盖。')

    def check(self):
        self.save();self.window.submit('map_check',{'source':self.source})

    def publish(self):
        if not self.note.text().strip():raise ValueError('请填写本次修改说明')
        self.save();self.window.submit('map_publish',{'source':self.source,'note':self.note.text()})

    def show_report(self,report):
        rows=[['错误',v.get('id',''),v['message']] for v in report['errors']]+[['提示',v.get('id',''),v['message']] for v in report['warnings']]
        if not rows:rows=[['通过','',f'设施可达性通过，{report.get("road_count",0)}条道路、{report.get("slice_count",0)}条切片。']]
        fill(self.issues,rows)
        self.issues.resizeRowsToContents()
        if report.get('traffic_only'):
            self.summary.setText('检查通过 · 通行属性变更保留原道路几何、切片和查询参数。')
            return
        lengths=report.get('parameter_source_length_m',{})
        self.summary.setText(('检查通过' if report['passed'] else '检查未通过，未替换运行模型')+f'；旧参数迁移 {lengths.get("length_weighted_transfer",0)/1000:.2f} km，工况回退 {lengths.get("similar_condition_fallback",0)/1000:.2f} km。')


def math_dist(a,b):
    import math
    return math.dist(a,b)
