"""Query the multi-day archive evidence without changing the active replay."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHeaderView, QHBoxLayout,
                               QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from history_review import LOADS, PERIODS, SOC_SCREEN, number, road_rows, station_rows


class HistoryReview(QDialog):
    def __init__(self,panel,data):
        super().__init__(panel)
        self.data=data
        self.fill=panel.fill
        self.setWindowTitle('实车标定核查 · 多日期、多换电站')
        self.resize(1230,755)
        outer=QVBoxLayout(self)
        title=QLabel(f'{data["dates"][0]} 至 {data["dates"][1]}   /   {data["vehicles"]} 辆实车   /   '
                     f'{sum(bool(r["count"]) and bool(r["station"]) for r in station_rows(data))} 个实车换电点   /   '
                     f'{len(data["stations"])} 个仿真站点')
        title.setStyleSheet('font-size:17px;font-weight:600;color:#213d57;padding:7px 0')
        outer.addWidget(title)
        filters=QHBoxLayout();outer.addLayout(filters)
        self.date=self.combo(filters,'实车日期',[('全部日期',None),*((date,date) for date in data['active_dates'])])
        self.period=self.combo(filters,'实车时段',[('全部时段',None),*((p,i) for i,p in enumerate(PERIODS))])
        self.reset=QPushButton('重置筛选');filters.addWidget(self.reset);filters.addStretch()
        self.tabs=QTabWidget();outer.addWidget(self.tabs,1)

        layout=self.page('同向道路分层', '实车时段按记录时钟划分，载荷由运输任务类型推断。仿真参考取同路段、同方向、'
                         '同载荷的整班行驶事件。点击某行查看逐日结果。')
        controls=QHBoxLayout();layout.addLayout(controls)
        self.direction=self.combo(controls,'方向',[('双向分列',None),('AB','ab'),('BA','ba')])
        self.load=self.combo(controls,'载荷',[('空重载分列',None),*((label,key) for key,label in LOADS.items())])
        self.watch=QCheckBox('只看原 5 个 BA 路段');self.watch.setChecked(True);controls.addWidget(self.watch);controls.addStretch()
        self.road_count=QLabel();layout.addWidget(self.road_count)
        self.roads=panel.make_table(['路段／方向','载荷推断','实车时段','车日／合格日','实车 s/100 m',
                                     '仿真 s/100 m','相对偏差','跨日判断'])
        self.widen(self.roads,0,3,7);layout.addWidget(self.roads,4)
        self.daily=panel.make_table(['实车日期','车辆数','实车 s/100 m','相对偏差'])
        layout.addWidget(self.daily,2)

        layout=self.page('换电站 SOC', '实车候选来自换电任务附近的停车与 SOC 跃升。结合历史设施边界和仿真地图定位。'
                         'FAC_024 对应本样本的历史换电点 1。历史换电点 2 保留原名。点击站点查看单次记录。')
        controls=QHBoxLayout();layout.addLayout(controls)
        self.station=self.combo(controls,'站点',[('全部站点',None),
                                *((s,s) for s in data['stations']+data['historical_sites']),('未匹配','')])
        controls.addStretch()
        self.swap_count=QLabel();layout.addWidget(self.swap_count)
        self.swaps=panel.make_table(['站点','实车事件／日','换前中位','换后中位',f'换后低于 {SOC_SCREEN}%',
                                     '30–90 s 中位','延时样本','归档事件','仿真换前／换后'])
        self.widen(self.swaps,0,4,8);layout.addWidget(self.swaps,2)
        self.events=panel.make_table(['车辆','实车时刻','换前 SOC','换后 SOC','30–90 s SOC','距最近站 m'])
        self.widen(self.events,1);layout.addWidget(self.events,3)

        layout=self.page('标定建议', '道路优先复核需同一载荷及同一时段至少有 3 个合格日期，'
                         '且至少 80% 的合格日期偏差同向并达到 20%。低 SOC 的筛查阈值为 95%。')
        self.advice=panel.make_table(['待复核项','当前筛选下的观察','标定前核验'])
        self.advice.setWordWrap(True);self.widen(self.advice,0);layout.addWidget(self.advice,1)
        close=QPushButton('关闭');close.clicked.connect(self.close);outer.addWidget(close)
        for control in (self.date,self.period,self.direction,self.load,self.station):
            control.currentIndexChanged.connect(self.refresh)
        self.watch.toggled.connect(self.refresh)
        self.reset.clicked.connect(self.clear_filters)
        self.roads.currentCellChanged.connect(self.show_day_rows)
        self.swaps.currentCellChanged.connect(self.show_swap_events)
        self.refresh()

    def page(self,name,description):
        widget=QWidget();layout=QVBoxLayout(widget)
        note=QLabel(description);note.setWordWrap(True);layout.addWidget(note)
        self.tabs.addTab(widget,name)
        return layout

    @staticmethod
    def combo(layout,name,options):
        label=QLabel(name);combo=QComboBox()
        for text,key in options:combo.addItem(text,key)
        label.setBuddy(combo);layout.addWidget(label);layout.addWidget(combo)
        return combo

    @staticmethod
    def widen(table,*columns):
        for column in columns:table.horizontalHeader().setSectionResizeMode(column,QHeaderView.ResizeMode.ResizeToContents)

    def clear_filters(self):
        controls=(self.date,self.period,self.direction,self.load,self.station,self.watch)
        for c in controls:c.blockSignals(True)
        for c in controls[:-1]:c.setCurrentIndex(0)
        self.watch.setChecked(True)
        for c in controls:c.blockSignals(False)
        self.refresh()

    def refresh(self,*_):
        day=self.date.currentData();band=self.period.currentData();payload=self.load.currentData()
        way=self.direction.currentData();physical=self.station.currentData()
        self.road_data=road_rows(self.data,day,band,payload,way,self.watch.isChecked())
        self.station_data=station_rows(self.data,day,band,physical)
        self.fill(self.roads,[(r['road']+' · '+r['direction'].upper(),LOADS[r['load']],PERIODS[r['period']],
                              f'{r["samples"]} / {r["eligible_days"]}',number(r['real']),number(r['sim']),
                              number(r['delta'],'%',True),r['verdict']) for r in self.road_data])
        valid=sum(r['delta'] is not None for r in self.road_data)
        self.road_count.setText(f'{len(self.road_data)} 个分层单元，其中 {valid} 个可比较。'
                                ' 车日累计距离至少 50 m，合格日至少有 2 辆实车。正偏差表示实车更慢。')
        road_first=next((n for n,r in enumerate(self.road_data) if r['verdict'].startswith('持续')),None)
        if road_first is None:road_first=next((n for n,r in enumerate(self.road_data) if r['delta'] is not None),0)
        if self.road_data:self.roads.setCurrentCell(road_first,0)
        self.show_day_rows(road_first if self.road_data else -1)
        self.fill(self.swaps,[(r['station'] or '未匹配',f'{r["count"]} / {r["days"]}',number(r['before'],'%'),
                               number(r['after'],'%'),f'{r["low"]}/{r["count"]}' if r['count'] else '—',
                               number(r['stable'],'%'),r['stable_n'],r['sim_n'],
                               number(r['sim_before'],'%')+' / '+number(r['sim_after'],'%')) for r in self.station_data])
        self.swap_count.setText('筛选后共 '+str(sum(r['count'] for r in self.station_data))
                                +' 个实车候选。延时 SOC 取跃升后 30–90 秒、距跃升点 65 米内的采样中位数。')
        station_first=next((n for n,r in enumerate(self.station_data) if r['count']>0),0)
        if self.station_data:self.swaps.setCurrentCell(station_first,0)
        self.show_swap_events(station_first if self.station_data else -1)
        self.show_advice()

    def show_day_rows(self,row,*_):
        values=self.road_data[row]['daily'] if 0<=row<len(self.road_data) else []
        self.fill(self.daily,[(d,n,number(seconds),number(error,'%',True)) for d,n,seconds,error in values])

    def show_swap_events(self,row,*_):
        events=self.station_data[row]['events'] if 0<=row<len(self.station_data) else []
        ordered=sorted(events,key=lambda event:event[1])
        self.fill(self.events,[(v,t,number(b,'%'),number(a,'%'),number(s,'%'),number(d))
                               for v,t,b,a,d,s,_,_,_ in ordered])
        for index,event in enumerate(ordered):
            self.events.item(index,5).setToolTip(f'最近仿真站为 {event[6]}。与次近站距离差 {number(event[7]," m")}。'
                                                +' 历史设施：'+(event[8] or '—'))

    def show_advice(self):
        entries=[]
        for key,sign in self.data['focus'].items():
            strata=[r for r in self.road_data if r['road']==key and r['focus']]
            if not strata:continue
            kept=[r for r in strata if r['verdict']==('持续偏慢' if sign>0 else '持续偏快')]
            flipped=[r for r in strata if r['verdict']==('持续偏快' if sign>0 else '持续偏慢')]
            text='、'.join(LOADS[r['load']]+' '+PERIODS[r['period']]+' '+number(r['delta'],'%',True) for r in kept+flipped)
            if not text:text='当前筛选未达到跨日复核门槛。'
            priority='优先检查对应方向的通行参数，先复核坡段和轨迹匹配。' if kept or flipped else '保留为观察项，优先补同载荷、同方向的独立样本。'
            entries.append((key+' BA',text,priority))
        for row in self.station_data:
            if not row['station'] or not row['count']:continue
            advice='用换电工单确认工位与采样时点，再评估换后 SOC 分布。'
            if not row['sim_n']:advice='先确认历史站与归档设施的对应关系，再建立分站换后 SOC 参照。'
            entries.append((row['station']+' 换后 SOC',
                            f'即时低于 {SOC_SCREEN}% 为 {row["low"]}/{row["count"]}，延时为 '
                            +(f'{row["stable_low"]}/{row["stable_n"]}。' if row['stable_n'] else '无记录。'),
                            advice))
        unmatched=next((row for row in self.station_data if not row['station'] and row['count']),None)
        if unmatched:
            distant=sum(event[4]>65 for event in unmatched['events'])
            entries.append(('站点归属',f'{unmatched["count"]} 个未匹配候选，距最近站超过 65 m 的有 {distant} 个。',
                            '利用换电工单与设施边界确认归属，辨别是否涉及其他站。'))
        self.fill(self.advice,entries)
        for index in range(self.advice.rowCount()):self.advice.setRowHeight(index,58)
