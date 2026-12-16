"""Indexed shift review. Times come from executed services only."""
from PySide6.QtWidgets import QWidget,QHBoxLayout,QComboBox,QPushButton,QLabel,QLineEdit,QCheckBox
from PySide6.QtCore import Qt

class WorkReview(QWidget):
    def __init__(self,w):
        super().__init__()
        self.w=w;self.events=[];self.filtered=[]
        row=QHBoxLayout(self);row.setContentsMargins(8,1,8,2)
        self.kind=QComboBox();self.kind.addItems(['全部作业','装载','卸料','换电'])
        self.search=QLineEdit();self.search.setPlaceholderText('车号 / 设施');self.search.setMaximumWidth(112)
        self.list=QComboBox();self.list.setMinimumContentsLength(24)
        self.list.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.angle=QComboBox();self.angle.addItems(['协同视角','侧视','俯视'])
        self.loop=QCheckBox('循环本段')
        for obj in (self.kind,self.search,self.list,self.angle,self.loop):row.addWidget(obj,int(obj==self.list))
        for name,step in [('上一段',-1),('定位',0),('下一段',1)]:
            b=QPushButton(name);row.addWidget(b);b.clicked.connect(lambda _,d=step:self.go(d))
        self.kind.currentIndexChanged.connect(self.filter);self.search.textChanged.connect(self.filter)
        self.list.activated.connect(lambda _:self.go(0));self.angle.activated.connect(self.orient)
        self.loop.clicked.connect(lambda checked:self.go(0) if checked else None)
        self.setToolTip('起止时间取自执行日志。装载按四斗演示，姿态、粉尘和近景停车位置为示意。')
        self.hide()
    def load(self,data):
        self.loop.setChecked(False);self.hide();self.events=[];self.search.clear()
        self.events=[]
        for e in data:
            start,end,kind,tid,fid=e
            if end<=start or kind not in ('loading','unloading','dumping','swapping'):continue
            name={'loading':'装载','swapping':'换电'}.get(kind,'卸料')
            self.events.append((start,end,name,str(tid),str(fid)))
        self.events.sort();self.filter()
    def filter(self,*_):
        self.loop.setChecked(False);s=self.search.text().lower().strip()
        self.filtered=[e for e in self.events if (not self.kind.currentIndex() or e[2]==self.kind.currentText()) and s in (e[3]+' '+e[4]).lower()]
        self.list.clear()
        self.list.addItems([f'{int(t//3600):02d}:{int(t//60%60):02d}:{int(t%60):02d}  {k}  {v}  {f}    {u-t:.0f} s' for t,u,k,v,f in self.filtered])
        self.list.setPlaceholderText('没有匹配的作业')
        self.loop.setEnabled(bool(self.filtered))
        self.sync()
    def sync(self):
        if not self.filtered or self.loop.isChecked():return
        t=getattr(self.w,'replay_time_s',0)
        self.list.setCurrentIndex(next((i for i,e in enumerate(self.filtered) if e[1]>t),len(self.filtered)-1))
    def clip(self):
        i=self.list.currentIndex()
        if self.isVisible() and 0<=i<len(self.filtered):return self.filtered[i]
    def go(self,d):
        if not self.filtered or not self.w.replay:return
        self.list.setCurrentIndex((self.list.currentIndex()+d)%len(self.filtered))
        if not self.clip():return
        start,end,k,v,f=self.clip()
        self.w.speed.setCurrentIndex(1)
        self.w.seek_replay_time(start+min(.05,(end-start)*.1))
        self.orient()
    def orient(self,*_):
        if not self.clip():return
        start,end,k,v,f=self.clip()
        view=self.w.replay_3d
        view.inspect.setChecked(False);view.scene.selectVehicle(v);view.camera('follow')
        heading=view.scene._index.get(v,{}).get('heading',0)
        a=self.angle.currentIndex()
        for key,value in dict(yaw=heading+([-43 if k=='装载' else -116,-86,0][a]),pitch=[-39 if f=='FAC_005' else -27,-17,-74][a],distance=[8.6 if k=='装载' else 7.8,8.2,10][a]).items():
            view.quick.rootObject().setProperty(key,value)
