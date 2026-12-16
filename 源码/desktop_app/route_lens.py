"""Read-only profiles. Store user annotations outside the run/project tree."""
from pathlib import Path
import math, hashlib, csv
from PySide6.QtCore import QTimer,Qt,QPointF,QRectF,QEvent
from PySide6.QtGui import QColor,QPen,QPainter,QBrush,QPolygonF
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QLabel,QComboBox,QPushButton,
 QGraphicsItem,QFileDialog,QDialog,QCheckBox,QDoubleSpinBox,QInputDialog,QApplication,QTableWidget,QTableWidgetItem,QHeaderView)
from core import read,write
from speed_trace import prepare
from locations import SOFTWARE_HOME
from vehicle_conditions_ui import LOOKUP_SOURCES,GRADE_SOURCES

def button(layout,text,fn):
    b=QPushButton(text);layout.addWidget(b);b.clicked.connect(lambda checked:fn());return b

def combo(row,options):
    box=QComboBox()
    for k,s in options.items():box.addItem(s,k)
    row.addWidget(box)
    return box

def store(w):
    key=hashlib.sha256(str(w.project.root.resolve()).lower().encode()).hexdigest()[:20]
    return SOFTWARE_HOME/'个人视图'/f'{key}.json'

def prefs(w):
    return read(store(w)) if store(w).exists() else {}

def save(w,**kw):
    path=store(w);path.parent.mkdir(exist_ok=True)
    write(path,{**prefs(w),**kw})

def ordered(mine,ids,node):
    segs={s['segment_id']:s for s in mine['segments']}
    for sid in ids:
        s=segs[sid]
        if s['from_node']==node:way='ab';node=s['to_node']
        elif s['to_node']==node:way='ba';node=s['from_node']
        else:raise ValueError('道路切片未连续连接：'+sid)
        yield s,way

def part(s,way,dt,soc,source,label):
    ab=way=='ab'
    z=s.get('z_start_m'),s.get('z_end_m')
    return dict(id=s['segment_id'],way=way.upper(),pts=s['points_m'][::1 if ab else -1],
                d=s['distance_m'],dt=dt,drop=soc,z0=z[not ab],z=z[ab],g=s.get('grade_'+way+'_pct'),
                source=source,stage=label,stop=False)

def profile(mine,query,request,payload):
    table={(r['segment_id'],r['direction']):r for r in query['rows'] if r['truck_type']=='dn145' and r['payload_state']==payload}
    node=next(f['node_id'] for f in mine['facilities'] if f['id']==request['from_id'])
    parts=list(ordered(mine,request['segment_ids'],node))
    rows=[]
    for s,way in parts:
        r=table[s['segment_id'],way];src=r['source'];grade=r.get('grade_source','unknown')
        rows.append(part(s,way,r['travel_time_min'],r['soc_delta_pct'],LOOKUP_SOURCES.get(src,src)+' · '+GRADE_SOURCES.get(grade,grade),'空载' if payload=='empty' else '重载'))
    for field,ref in [('d',request['distance_km']*1000),('dt',request['travel_time_min']),('drop',request['soc_delta_pct'])]:
        if not math.isclose(sum(x[field] for x in rows),ref,abs_tol=1e-5):raise ValueError('切片合计与路线不符，请重新查询。')
    return rows

def cumulative(rows,soc,capacity):
    m=t=e=0.
    for r in rows:
        r.update(m0=m,t0=t,e0=e,s0=soc)
        m+=r['d'];t+=r['dt']
        e=e+r['drop']*capacity/100 if e!=None and r['drop']!=None else None
        if r.get('initial') is not None:soc=r['initial'];r['s0']=soc
        soc=soc-r['drop'] if soc is not None and r['drop'] is not None else None
        r.update(m=m,t=t,e=e,s=soc,v=.06*r['d']/r['dt'] if r['dt'] else 0.,
                 k=r['drop']*capacity*10/r['d'] if r['d'] and r['drop'] is not None else None)
    return rows

fields={'z':'高程 m','v':'车速 km/h','g':'坡度 %','e':'累计耗电 kWh','s':'SOC %','k':'电耗 kWh/km'}
def fmt(v):return '—' if v is None else f'{v:.2f}'

def trace_line(rows,key,field,x,y):
    line=QPolygonF()
    for r in rows:
        start=r[key+'0']
        for f,v in r.get(field+'_trace',[]):
            line.append(QPointF(x(start+f*(r[key]-start)),y(v)))
    return line

class Plot(QWidget):
    def __init__(self,lens):
        super().__init__();self.l=lens;self.setMinimumHeight(135);self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.drag=None;self.lock=False
        self.setToolTip('悬停定位 · 单击锁定 · 拖选统计 · 左右键逐片 · Esc 清除选择')
    def paintEvent(self,ev):
        p=QPainter(self);p.fillRect(self.rect(),QColor('white'));p.setRenderHint(QPainter.RenderHint.Antialiasing)
        l=self.l;rows=l.rows
        if not rows:return
        key=l.axis.currentData();end=max(.001,rows[-1][key])
        x=lambda v:58+(self.width()-116)*v/end
        h=self.height()-49
        for i in range(5):
            xx=x(end*i/4);y=22+h*i/4
            p.setPen(QColor('#e4edf4'));p.drawLine(58,int(y),self.width()-58,int(y))
            p.setPen(QColor('#537184'));p.drawText(QRectF(xx-40,h+25,80,21),Qt.AlignmentFlag.AlignCenter,f'{end*i/4:.1f}')
        for r in rows:
            if r['stop']:p.fillRect(QRectF(x(r[key+'0']),22,max(2,x(r[key])-x(r[key+'0'])),h),QColor('#45f7b552'))
        if l.sel:
            a,b=l.sel;p.fillRect(QRectF(x(rows[a][key+'0']),22,x(rows[b][key])-x(rows[a][key+'0']),h),QColor('#3626b69d'))
        mode=l.left.currentData()
        smooth=l.smooth.isChecked()
        if mode in ('bothV','bothK'):
            field='v' if mode=='bothV' else 'k'
            vals=[r[j+field] for r in rows for j in ('empty','loaded') if r.get(j+field)!=None]
            if smooth and field=='v':
                vals=[v for r in rows for j in ('empty','loaded') for _,v in r.get(j+'v_trace',[])]
            if vals:
                lo,hi=min(0,min(vals)),max(0,max(vals));hi=max(hi,lo+.01)
                for j in range(5):
                    value=hi-(hi-lo)*j/4;p.setPen(QColor('#456177'));p.drawText(3,int(26+j*h/4),fmt(value))
                for prefix,title,color,lx in [('empty','空载','#2264ae',56),('loaded','重载','#a95415',230)]:
                    p.setPen(QColor(color));p.drawText(lx,16,title+' · '+fields[field])
                    p.setPen(QPen(QColor(color),2))
                    if smooth and field=='v':
                        p.drawPolyline(trace_line(rows,key,prefix+'v',x,lambda val:22+h*(hi-val)/(hi-lo)))
                        continue
                    line=QPolygonF()
                    for r in rows:
                        val=r.get(prefix+field)
                        if val==None:
                            p.drawPolyline(line);line=QPolygonF();continue
                        yy=22+h*(hi-val)/(hi-lo)
                        for col in (key+'0',key):line.append(QPointF(x(r[col]),yy))
                    p.drawPolyline(line)
        for side,(box,color) in enumerate([(l.left,'#1c68a5'),(l.right,'#00806c')]):
            if mode in ('bothV','bothK'):break
            k=box.currentData()
            vals=[r.get(j) for r in rows for j in (k,k+'0') if r.get(j)!=None]
            if smooth and k=='v':vals=[v for r in rows for _,v in r['v_trace']]
            if not vals:continue
            lo,hi=min(vals),max(vals)
            if hi-lo<.001:lo-=.5;hi+=.5
            y=lambda v:22+h*(hi-v)/(hi-lo)
            p.setPen(QColor(color));p.drawText(8 if not side else self.width()-148,16,('估算车速 km/h' if smooth else '区间均速 km/h') if k=='v' else fields[k])
            for j in range(5):
                value=hi-(hi-lo)*j/4
                p.drawText(QRectF(self.width()-56 if side else 0,y(value)-10,56,20),Qt.AlignmentFlag.AlignCenter,fmt(value))
            p.setPen(QPen(QColor(color),1.9))
            if smooth and k=='v':
                p.drawPolyline(trace_line(rows,key,k,x,y))
                continue
            line=QPolygonF()
            for r in rows:
                a,b=r.get(k+'0',r[k]),r[k]
                if a is None or b is None:
                    p.drawPolyline(line);line=QPolygonF();continue
                line.append(QPointF(x(r[key+'0']),y(a)));line.append(QPointF(x(r[key]),y(b)))
            p.drawPolyline(line)
        xx=x(rows[l.i][key])
        p.setPen(QPen(QColor('#da6a18'),2));p.drawLine(QPointF(xx,21),QPointF(xx,22+h))
    def at(self,e):
        l=self.l;key=l.axis.currentData()
        x=(e.position().x()-58)/max(1,self.width()-116)*l.rows[-1][key]
        return next((j for j,r in enumerate(l.rows) if r[key]>=x),len(l.rows)-1)
    def mouseMoveEvent(self,e):
        if self.l.rows and (not self.lock or self.drag!=None):
            i=self.at(e)
            if self.drag!=None:self.l.sel=tuple(sorted((i,self.drag)))
            self.l.cursor_at(i)
    def mousePressEvent(self,e):
        if not self.l.rows:return
        if e.button()==Qt.MouseButton.RightButton:QApplication.clipboard().setText(self.l.info.text());return
        i=self.at(e);self.drag=i;self.l.sel=None;self.lock=not self.lock or i!=self.l.i;self.l.cursor_at(i)
    def mouseReleaseEvent(self,e):
        if self.l.sel:self.lock=True
        self.drag=None
    def mouseDoubleClickEvent(self,e):self.l.zoom()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key.Key_Escape:self.lock=False;self.l.sel=None;self.l.cursor_at(self.l.i)
        elif e.key() in (Qt.Key.Key_Left,Qt.Key.Key_Right):
            self.lock=True;self.l.cursor_at(self.l.i+(1 if e.key()==Qt.Key.Key_Right else -1))
        else:super().keyPressEvent(e)

class Lens(QWidget):
    def __init__(self,w,view,trip=False):
        super().__init__();self.w=w;self.view=view;self.trip=trip
        self.rows=[];self.items=[];self.i=0;self.sel=None
        lay=QVBoxLayout(self);lay.setContentsMargins(0,0,0,0);lay.setSpacing(3)
        row=QHBoxLayout();lay.addLayout(row)
        self.axis=combo(row,{'m':'里程 m','t':'时间 min'})
        self.left=combo(row,fields);self.right=combo(row,fields);self.right.setCurrentIndex(1)
        self.color=combo(row,{'':'路线着色','g':'坡度','v':'车速','k':'电耗'})
        if not trip:
            for key,title in (('bothV','空重车速'),('bothK','空重电耗')):self.left.addItem(title,key)
            self.left.currentIndexChanged.connect(lambda *_:self.right.setEnabled(self.left.currentData() not in ('bothV','bothK')))
        self.soc=QDoubleSpinBox();self.soc.setRange(0,100);self.soc.setValue(100);self.soc.setPrefix('起始 ');self.soc.setSuffix('%')
        if not trip:row.addWidget(self.soc)
        else:self.axis.setCurrentIndex(1)
        button(row,'定位',self.zoom);button(row,'导出 CSV',lambda:w.guarded(self.export))
        self.smooth=QCheckBox('动力平滑')
        self.smooth.setChecked(True)
        self.smooth.setToolTip('DN145 空车 58 t，重载按额定 87 t 载荷估算。结合 600 kW、坡度和阻力限制车速。\n曲线仅表示速度趋势，时间轴沿用原分段用时。取消勾选查看原始区间均速。')
        row.addWidget(self.smooth)
        self.smooth.toggled.connect(lambda *_:self.cursor_at(self.i))
        row.addStretch()
        self.plot=Plot(self);lay.addWidget(self.plot)
        for c in (self.axis,self.left,self.right):c.currentIndexChanged.connect(lambda *_:self.cursor_at(self.i))
        self.color.currentIndexChanged.connect(self.draw);self.soc.valueChanged.connect(self.refresh)
        self.info=QLabel();self.info.setWordWrap(True);self.info.setStyleSheet('color:#165378;padding:2px')
        lay.addWidget(self.info)
        self.legend=QLabel();self.legend.setWordWrap(True);lay.addWidget(self.legend)
        view.viewport().installEventFilter(self)
        self.hide()
    def eventFilter(self,obj,e):
        if self.rows and self.isVisible() and e.type()==QEvent.Type.MouseButtonRelease and not self.view._drag_moved and e.button()==Qt.MouseButton.LeftButton:
            pos=self.view.mapToScene(e.position().toPoint());best=[]
            for j,r in enumerate(self.rows):
                for a,b in zip(r['pts'],r['pts'][1:]):
                    dx,dy=b[0]-a[0],b[1]-a[1];u=pos.x()-a[0];v=-pos.y()-a[1]
                    t=min(1,max(0,(u*dx+v*dy)/max(.0001,dx*dx+dy*dy)))
                    best.append((math.hypot(u-t*dx,v-t*dy),j))
            if best:
                d,j=min(best)
                if d*self.view.transform().m11()<10:
                    found=list(dict.fromkeys(k for dist,k in best if dist<d+.01))
                    if self.i in found:j=found[(found.index(self.i)+1)%len(found)]
                    self.sel=None;self.plot.lock=True;self.cursor_at(j);self.plot.setFocus()
        return False
    def set_rows(self,rows,capacity=800,initial=100,through=False):
        cumulative(rows,initial,capacity)
        prepare(rows,through)
        self.rows=rows;self.capacity=capacity;self.initial=initial;self.i=0;self.sel=None;self.plot.lock=False
        self.setVisible(bool(rows));self.refresh()
        if rows:QTimer.singleShot(0,self.fit_route)
    def fit_route(self):
        points=[p for r in self.rows for p in r['pts']]
        if not points or not self.view.isVisible():return
        xs,ys=zip(*points);rect=QRectF(min(xs)-60,-max(ys)-60,max(xs)-min(xs)+120,max(ys)-min(ys)+120)
        self.view.fitInView(rect,Qt.AspectRatioMode.KeepAspectRatio);self.view._fit_on_resize=False;self.view.update_labels()
    def refresh(self,*_):
        cumulative(self.rows,self.initial if self.trip else self.soc.value(),self.capacity)
        self.draw()
    def draw(self,*_):
        scene=self.view.scene()
        for item in self.items:
            try:
                if item.scene()==scene:scene.removeItem(item)
            except RuntimeError:pass
        self.items=[]
        if not self.rows:return
        k=self.color.currentData();vals=[r[k] for r in self.rows if k and r[k]!=None and not r['stop']]
        lo=min(vals or [0]);hi=max(vals or [0])
        for r in self.rows:
            if not r['pts'] or r['stop']:continue
            color=('#4686b1' if self.trip and r['stage']=='空驶' else '#ef8724')
            if k:
                color='#919da3' if r[k]==None else QColor.fromHsv(int(209-205*(r[k]-lo)/max(.000001,hi-lo)),191,208).name()
            item=self.view.road_overlay(r['pts'],color,5);item.setZValue(6)
            item.setData(1,'profile');item.setToolTip(r['id']+' '+r['way']);self.items.append(item)
        self.pin=scene.addEllipse(-6,-6,12,12,QPen(QColor('white'),2),QBrush(QColor('#b93165')))
        self.pin.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True);self.pin.setZValue(20);self.items.append(self.pin)
        self.legend.setText((f'蓝 → 红  {fields[k]}  {lo:.2f} 至 {hi:.2f}    ' if k and vals else '')+'拖选统计 · 单击锁定 · 双击放大 · ← → 逐段 · Esc 解锁'+('   |   金色为停留' if self.trip else '   |   按 800 kWh 换算，SOC 为需求推算'))
        self.cursor_at(self.i)
    def cursor_at(self,i):
        if not self.rows:return
        self.i=max(0,min(i,len(self.rows)-1));r=self.rows[self.i]
        self.pin.setVisible(bool(r['pts']))
        if r['pts']:
            x,y=r['pts'][-1];self.pin.setPos(x,-y)
        desc=f"{self.i+1}/{len(self.rows)}  {r['id']} {r['way']} · {r['stage']}   {r['m']:.0f} m / {r['t']:.2f} min    高程 {fmt(r['z'])} m   坡度 {fmt(r['g'])}%   均速 {fmt(r['v'])} km/h   SOC {fmt(r['s'])}%   累计 {fmt(r['e'])} kWh   {r['source']}"
        if self.left.currentData() in ('bothV','bothK'):
            key='v' if self.left.currentData()=='bothV' else 'k'
            desc=f"{r['id']} {r['way']}   空载 {fmt(r.get('empty'+key))} / 重载 {fmt(r.get('loaded'+key))}   {fields[key]}    同路径 · 横轴按当前查询载荷    地图高程 {fmt(r['z'])} m"
        if self.smooth.isChecked():
            if self.left.currentData()=='bothV':
                desc='片末估速 '+ ' / '.join(fmt((r.get(k+'_trace') or [(0,None)])[-1][1]) for k in ('emptyv','loadedv'))+' km/h · '+desc.replace('空载 ','空载均值 ')
            elif 'v' in (self.left.currentData(),self.right.currentData()) and r['v_trace']:
                desc=f"片末估速 {r['v_trace'][-1][1]:.1f} km/h · "+desc
        if self.sel:
            a,b=self.sel;u=self.rows[a];v=self.rows[b]
            desc=f"选段 {a+1}–{b+1}   {v['m']-u['m0']:.1f} m    {v['t']-u['t0']:.2f} min    {fmt(v['e']-u['e0'] if v['e']!=None else None)} kWh   |   "+desc
        self.info.setText(desc);self.plot.update()
    def zoom(self):
        if self.rows and self.pin.isVisible():
            p=self.pin.pos();self.view._fit_on_resize=False;self.view.fitInView(QRectF(p.x()-180,p.y()-85,360,170),Qt.AspectRatioMode.KeepAspectRatio)
    def export(self):
        file=QFileDialog.getSaveFileName(self,'导出当前剖面','路线纵断面.csv','CSV (*.csv)')[0]
        if not file:return
        with open(file,'w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(['序号','道路切片','方向','阶段','距离m','时长min','起点高程m','终点高程m','坡度%','车速km/h','里程m','累计时间min','SOC%','累计耗电kWh','电耗kWh/km','依据','空载km/h','重载km/h','空载kWh/km','重载kWh/km'])
            for j,r in enumerate(self.rows,1):writer.writerow([j]+[r.get(k) for k in 'id way stage d dt z0 z g v m t s e k source emptyv loadedv emptyk loadedk'.split()])


class RoutePanel:
    def __init__(self,w,layout,row):
        self.w=w;self.current=None
        self.lens=Lens(w,w.map)
        bar=QHBoxLayout();layout.addLayout(bar);layout.addWidget(self.lens)
        button(bar,'⇄ 交换起终点',self.flip)
        self.hist=QComboBox();self.hist.setMinimumContentsLength(14);self.hist.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);bar.addWidget(self.hist,1);self.hist.activated.connect(self.restore)
        self.star=button(bar,'☆ 收藏',lambda:w.guarded(self.fav))
        self.toggle=button(bar,'纵断面',lambda:self.lens.setVisible(self.toggle.isChecked() and bool(self.lens.rows)));self.toggle.setCheckable(True)
        self.reset()
        for c in (w.from_id,w.to_id,w.load):c.currentIndexChanged.connect(self.clear)
        w.map.selected.connect(lambda hit:w.guarded(lambda:self.road(hit['road_id'])) if hit.get('kind') in ('道路切片','道路') and hit.get('road_id') else None)
    def clear(self,*_):
        self.single=None;self.current=None;self.lens.set_rows([]);self.w.map.path([])
        self.star.setEnabled(False);self.toggle.setEnabled(False);self.toggle.setChecked(False)
        self.w.route_summary.setText('查询设施路线，或点选地图道路查看纵断面。')
    def reset(self):
        self.clear();self.table=None;self.options()
    def options(self):
        w=self.w;self.hist.clear();self.hist.addItem('收藏与最近查询')
        if not w.project:return
        data=prefs(w);fav=data.get('favorites',[])
        for val in fav+[v for v in data.get('history',[]) if v not in fav]:
            if val[0]!=w.project.current_revision:continue
            label=' → '.join(val[1:3])+' · '+('重载' if val[-1]=='loaded' else '空载')
            self.hist.addItem(('★  ' if val in fav else '')+label,val)
        self.star.setText('取消收藏' if self.current in fav else '☆ 收藏')
    def restore(self,i):
        x=self.hist.itemData(i)
        if not x:return
        for c,k in zip((self.w.from_id,self.w.to_id,self.w.load),x[1:]):c.setCurrentIndex(c.findData(k))
        self.w.guarded(self.w.query_route)
    def fav(self):
        if not self.current:return
        a=prefs(self.w).get('favorites',[])
        if self.current in a:a.remove(self.current)
        else:a.insert(0,self.current)
        save(self.w,favorites=a);self.options()
    def flip(self):
        if self.single:
            rid,way=self.single
            self.w.guarded(lambda:self.road(rid,'ba' if way=='ab' else 'ab'));return
        w=self.w;a,b=w.from_id.currentIndex(),w.to_id.currentIndex()
        w.from_id.setCurrentIndex(b);w.to_id.setCurrentIndex(a)
        if a!=b and min(a,b)>=0:w.guarded(w.query_route)
    def table_data(self):
        if self.table is None:self.table=read(self.w.project.model_dir()/'query_joint_shrinkage_100.json')
        return self.table
    def display(self,rows,through=False):
        lookup={(r['segment_id'],r['direction'],r['payload_state']):r for r in self.table_data()['rows'] if r['truck_type']=='dn145'}
        for r in rows:
            for state in ('empty','loaded'):
                src=lookup.get((r['id'],r['way'].lower(),state))
                if src and src['travel_time_min'] and r['d']:
                    r[state+'v']=r['d']*.06/src['travel_time_min']
                    r[state+'k']=src['soc_delta_pct']*8000/r['d']
        self.lens.set_rows(rows,through=through);self.toggle.setEnabled(bool(rows));self.toggle.setChecked(bool(rows))
    def result(self,r):
        w=self.w;load=w.last_payload
        if r['mine_revision']!=w.project.current_revision:raise ValueError('地图版本已切换，请重新查询')
        for c,k in zip((w.from_id,w.to_id,w.load),(r['from_id'],r['to_id'],load)):
            c.blockSignals(True);c.setCurrentIndex(c.findData(k));c.blockSignals(False)
        rows=profile(w.mine,self.table_data(),r,load)
        self.display(rows)
        self.single=None
        self.current=[w.project.current_revision,r['from_id'],r['to_id'],load]
        save(w,history=([self.current]+[h for h in prefs(w).get('history',[]) if h!=self.current])[:10])
        self.star.setEnabled(True);self.options()
    def road(self,rid,way=None):
        w=self.w
        parts=sorted((s for s in w.mine['segments'] if s.get('road_id')==rid),key=lambda s:s.get('fraction_start',0))
        if not parts:return
        from operations import road_directions
        allowed=road_directions(w.mine).get(rid,'both')
        if allowed=='closed':self.clear();w.route_summary.setText(rid+' 已封闭');return
        way=way or ('ba' if allowed=='ba' else 'ab')
        if allowed in ('ab','ba') and way!=allowed:raise ValueError('当前方向禁止通行')
        if way=='ba':parts.reverse()
        tab={r['segment_id']:r for r in self.table_data()['rows'] if r['direction']==way and r['truck_type']=='dn145' and r['payload_state']==w.load.currentData()}
        rows=[]
        for s in parts:
            r=tab[s['segment_id']];src=r['source']
            rows.append(part(s,way,r['travel_time_min'],r['soc_delta_pct'],LOOKUP_SOURCES.get(src,src)+' · 地图高程',w.load.currentText()))
        self.clear();self.single=(rid,way)
        self.display(rows,through=True)
        w.route_summary.setText(f"单路段 · {rid} / {way.upper()}   {rows[-1]['m']:.0f} m   {rows[-1]['t']:.2f} min   {rows[-1]['e']:.2f} kWh   路线库估算")
        p=[v for r in rows for v in r['pts']];xs,ys=zip(*p)
        w.map.fitInView(QRectF(min(xs)-55,-max(ys)-55,max(xs)-min(xs)+110,max(ys)-min(ys)+110),Qt.AspectRatioMode.KeepAspectRatio);w.map._fit_on_resize=False

def stages(w,v):
    if not w.traffic_replay:return w.by_truck[v]
    a=w.review_data;net=w.traffic_replay;out=[]
    for t in a['services']:
        if str(t['vehicle'])!=v:continue
        for k,x,y in [('queue',t['queue_enter_s'],t['start_s']),(t['kind'],t['start_s'],t['end_s'])]:
            if y>x:out.append(dict(state=k,start=x/60,end=y/60,to=t['resource']))
    for t in a['road_events']:
        if str(t['physical_vehicle'])!=v:continue
        road,lo,hi,*_=net.paths[t['road']]
        way=t['direction']
        seq=[net.position(t['road'],way,j/10) for j in range(11)]
        m=w.replay_map.mine['metadata'];x,y=m['origin_lonlat'];factor=m['earth_radius_m']*math.pi/180
        pts=[[(p[0]-x)*factor*math.cos(math.radians(y)),(p[1]-y)*factor] for p,_,_ in seq]
        out.append(dict(start=t['entry_s']/60,end=t['exit_s']/60,state='travel',edge=(pts,seq[0][2],seq[-1][2],hi-lo,way,t['road'])))
    return sorted(out,key=lambda r:r['start'])

names={'queue_load':'装载等待','loading':'装载','dumping':'卸料','unloading':'卸料','queue_dump':'卸载等待','queue_unload':'卸载等待','loaded_haul':'重运','to_loader':'空驶','travel':'行驶','queue':'设施等待','dispatch_hold':'调度等待'}
def trip_parts(w,ev):
    start,end,kind,v,f=ev
    if kind=='换电':raise ValueError('换电是独立服务，请选装载或卸料记录查看运输任务。')
    ts=stages(w,v)
    j=next(i for i,r in enumerate(ts) if abs(r['start']*60-start)<.01 and r['state'] in ('loading','unloading','dumping'))
    load=next((i for i in range(j,-1,-1) if ts[i]['state']=='loading'),None)
    if load is None:raise ValueError('本趟缺少装载记录')
    stop=next((i for i in range(load+1,len(ts)) if ts[i]['state'] in ('loading','unloading','dumping','swapping')),None)
    if stop is None or ts[stop]['state'] not in ('unloading','dumping') or stop<j:raise ValueError('本趟未记录完整卸料，不能拼接其他任务')
    first=load
    while first>0 and ts[first-1]['state'] in ('queue_load','to_loader','dispatch_hold','queue','travel'):first-=1
    mine=w.replay_map.mine;nodes={f['id']:f['node_id'] for f in mine['facilities']}
    parts=[];summary={};last=ts[first]['start']
    def idle(label,dt,point,z,fid,drop=0):
        parts.append(dict(stage=label,id=fid or '—',way='',pts=[point] if point else [],z=z,z0=z,g=None,d=0.,dt=dt,drop=drop,source='班次事件',stop=True))
        summary[label]=summary.get(label,0)+dt
    for i in range(first,stop+1):
        r=ts[i];state=r['state'];dt=r['end']-r['start'];label=names.get(state,state);fid=r.get('to','')
        point=parts[-1]['pts'][-1] if parts and parts[-1]['pts'] else None;z=parts[-1]['z'] if parts else None
        if r['start']>last+.00001:idle('未分段间隔',r['start']-last,point,z,'')
        last=r['end']
        if state=='travel':
            label='空驶' if i<load else '重运'
            pts,za,zb,d,way,rid=r['edge']
            parts.append(dict(id=rid,way=way,pts=pts,z0=za,z=zb,g=100*(zb-za)/max(.01,d),d=d,dt=dt,drop=None,source='归档通行均速 · 地图高程',stage=label,stop=False))
        elif state in ('to_loader','loaded_haul') and r.get('segment_ids'):
            path=list(ordered(mine,r['segment_ids'],nodes[r['from']]))
            dist=sum(s['distance_m'] for s,_ in path)
            for s,way in path:
                frac=s['distance_m']/max(.000001,dist)
                parts.append(part(s,way,dt*frac,(r.get('realized_soc_delta_pct') or 0)*frac,'地图高程 · 行程用时与SOC按里程分配',label))
        elif state in ('to_loader','loaded_haul'):
            parts.append(dict(id=fid,way='',pts=[],z0=None,z=None,g=None,d=r.get('distance_m',0),dt=dt,drop=r.get('realized_soc_delta_pct'),source='缺少轨迹，仅记录行程',stage=label,stop=False))
        else:
            idle(label,dt,point,z,fid,r.get('realized_soc_delta_pct') or 0);continue
        summary[label]=summary.get(label,0)+dt
    return parts,summary,ts[first].get('_soc_start'),ts[first]['start']

def trip(w):
    ev=w.work_review.clip()
    if not ev:raise ValueError('请在作业复盘中选中装载或卸料。')
    rows,summary,soc,start=trip_parts(w,ev)
    w.play_timer.stop();w.play_button.setText('播放')
    d=QDialog(w);d.resize(1110,780);d.setWindowTitle('本趟运输 · '+ev[3])
    lay=QVBoxLayout(d);head=QHBoxLayout();lay.addLayout(head)
    head.addWidget(QLabel(f'车辆 {ev[3]}    班次第 {start:.2f} 分钟起'))
    checkbox=QCheckBox('包含等待与服务');checkbox.setChecked(True);head.addWidget(checkbox)
    status=QLabel();head.addWidget(status,1)
    view=type(w.map)();view.load(w.replay_map.mine);lay.addWidget(view,1)
    lens=Lens(w,view,True);lay.addWidget(lens)
    if w.traffic_replay:
        lens.color.removeItem(lens.color.findData('k'))
        for c in (lens.left,lens.right):
            for k in ('s','k','e'):c.removeItem(c.findData(k))
    strip=QHBoxLayout();strip.setSpacing(1);lay.insertLayout(1,strip)
    caption=QLabel();caption.setWordWrap(True);lay.insertWidget(2,caption)
    if not w.traffic_replay:
        caption.setToolTip('空驶、重运的时长和 SOC 取自每段行程的执行记录。切片按里程分配，平滑曲线为动力学估速，取消勾选可查看行程均速。')
    status.setWordWrap(True)
    def refresh():
        used=[r.copy() for r in rows if checkbox.isChecked() or not r['stop']]
        lens.set_rows(used,800,soc)
        while strip.count():
            old=strip.takeAt(0).widget();old.hide();old.deleteLater()
        import itertools
        offset=0
        for name,group in itertools.groupby(used,lambda r:r['stage']):
            chunk=list(group);val=sum(r['dt'] for r in chunk)
            color={'空驶':'#5989ae','重运':'#115b86','装载':'#008575','卸料':'#7758a8'}.get(name,'#b36b1d')
            bar=QPushButton('');bar.setMinimumWidth(2);bar.setFixedHeight(19)
            bar.setStyleSheet(f'background:{color};border:none;min-width:1px;padding:0px')
            bar.setToolTip(f'{name}  {val:.2f} min · 点击定位')
            def locate(checked=False,i=offset):
                lens.plot.lock=True;lens.cursor_at(i)
            bar.clicked.connect(locate)
            strip.addWidget(bar,max(1,round(val*100)));offset+=len(chunk)
        caption.setText('　'.join(f'{k}  {val:.2f} min' for k,val in summary.items() if checkbox.isChecked() or k in ('空驶','重运')))
        status.setText(f"合计 {sum(r['dt'] for r in used):.2f} min    点击色条定位阶段"+(' · 电量未按道路拆分' if w.traffic_replay else ' · 切片用时与 SOC 按里程分配'))
    checkbox.toggled.connect(refresh);refresh()
    d.exec();d.deleteLater()


def snapshot(w,file=None):
    if not file:file=QFileDialog.getSaveFileName(w,'三维画面 · PNG','矿区回放.png','PNG (*.png)')[0]
    if not file:return
    v=w.replay_3d.quick;root=v.rootObject()
    lo,hi=v.minimumSize(),v.maximumSize()
    try:
        v.setFixedSize(2560,1440)
        root.updateLabels()
        img=v.grabFramebuffer()
        if img.isNull() or not img.save(file,'PNG'):raise ValueError('截图保存失败')
    finally:
        v.setMinimumSize(lo);v.setMaximumSize(hi);v.updateGeometry()
    w.log.appendPlainText(f'三维截图 {img.width()} × {img.height()}   {file}')

def mark(w,note=None):
    if not w.replay:raise ValueError('请先打开回放')
    if note is None:
        w.play_timer.stop();w.play_button.setText('播放')
        note,ok=QInputDialog.getText(w,'记录此刻','书签备注')
        if not ok:return
    v=w.replay_3d;root=v.quick.rootObject()
    camera={k:root.property(k) for k in ['yaw','pitch','distance','panX','panY','panZ','cameraMode']}
    entry=dict(t=w.replay_time_s,tag=w.replay_clock.text()+'  '+note,vehicle=v.scene.selectedId,facility=v.scene.selectedFacility.get('id'),camera=camera)
    key=w.review_key;marks=prefs(w).get('marks',{})
    marks[key]=[entry]+marks.get(key,[])
    save(w,marks=marks);w.review_saved.setText(f'书签 ({len(marks[key])})')

def recall(w,i=None):
    marks=prefs(w).get('marks',{}).get(w.review_key,[])
    if not marks:raise ValueError('当前班次尚无书签，请先点击“记录此刻”。')
    if i is None:
        opts=[f"{j+1}   {m['tag']}   {m['vehicle'] or m['facility'] or '全景'}" for j,m in enumerate(marks)]
        pick,ok=QInputDialog.getItem(w,'本班次书签','恢复时刻与相机',opts,0,False)
        if not ok:return
        i=opts.index(pick)
    m=marks[i];v=w.replay_3d;w.work_review.loop.setChecked(False);w.seek_replay_time(m['t'])
    v.scene.selectVehicle(m['vehicle'] or '')
    if m['facility']:v.scene.selectFacility(m['facility'])
    v.camera(m['camera']['cameraMode'])
    for k,val in m['camera'].items():v.quick.rootObject().setProperty(k,val)

def setup_review(w):
    bar=QHBoxLayout();w.work_review.layout().setContentsMargins(0,0,0,0)
    tools=QWidget();tools.setLayout(bar);bar.setContentsMargins(8,0,8,2)
    w.replay_3d.layout().insertWidget(2,tools);tools.hide();w.review_toggle.toggled.connect(tools.setVisible)
    button(bar,'本趟运输',lambda:w.guarded(lambda:trip(w)))
    button(bar,'记录此刻',lambda:w.guarded(lambda:mark(w)))
    w.review_saved=button(bar,'本班书签',lambda:w.guarded(lambda:recall(w)))
    button(bar,'高清截图',lambda:w.guarded(lambda:snapshot(w)))
    bar.addStretch()
