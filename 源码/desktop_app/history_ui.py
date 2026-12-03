"""Real GPS/SOC comparison on the simulation replay clock."""
from pathlib import Path
from datetime import timedelta
from html import escape

from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox,
                               QDoubleSpinBox, QSplitter, QTabWidget, QFileDialog, QGraphicsItem,
                               QCheckBox)

from core import ASSETS, read, sha
from history_batch import BatchEvidence
from history_match import RoadMatcher
from history_replay import read_tracks, TrackReplay, observed_road_totals, traffic_road_totals
from replay_events import replay_clock


HISTORICAL='#008879'
SIMULATED='#b35c15'


class HistoryComparison(QWidget):
    def __init__(self,window,map_class,make_table,fill_table):
        super().__init__()
        self.window=window;self.fill=fill_table;self.make_table=make_table
        self.mine=None;self.matcher=None;self.tracks={};self.track=None;self.source=''
        self.alignment='';self.research=None;self.legacy=None;self.frames={}
        self.jump_rows={};self.marker_labels={}
        self.batch=None;self.batch_dialog=None;self.review_dialog=None;self.exact_anchor=None
        self.sample_locations={}
        layout=QVBoxLayout(self);layout.setContentsMargins(7,6,7,6)
        actions=QHBoxLayout()
        demo=QPushButton('载入实车样例');demo.setProperty('primary',True)
        demo.clicked.connect(lambda:window.guarded(self.load_demo));actions.addWidget(demo)
        import_button=QPushButton('导入 GPS/SOC CSV')
        import_button.setToolTip('字段：vehicle_id、timestamp、longitude、latitude、soc_pct、speed_mps')
        import_button.clicked.connect(lambda:window.guarded(self.import_csv));actions.addWidget(import_button)
        self.actual=QComboBox();self.sim=QComboBox()
        actions.addWidget(QLabel('实车'));actions.addWidget(self.actual,1)
        actions.addWidget(QLabel('仿真'));actions.addWidget(self.sim,1)
        self.anchor=QDoubleSpinBox();self.anchor.setDecimals(2);self.anchor.setSuffix(' min')
        self.anchor.setToolTip('实车首个采样点在仿真班次中的对应时刻')
        actions.addWidget(QLabel('实车起点对应仿真'));actions.addWidget(self.anchor)
        layout.addLayout(actions)
        batch_controls=QHBoxLayout()
        batch_button=QPushButton('载入多车多时段样例');batch_button.setProperty('primary',True)
        batch_button.clicked.connect(lambda:window.guarded(self.load_batch));batch_controls.addWidget(batch_button)
        self.clip_select=QComboBox();self.clip_select.setEnabled(False)
        batch_controls.addWidget(QLabel('实车时段'));batch_controls.addWidget(self.clip_select,1)
        self.summary_button=QPushButton('查看多车汇总');self.summary_button.setEnabled(False)
        self.summary_button.clicked.connect(self.show_batch_summary);batch_controls.addWidget(self.summary_button)
        self.review_button=QPushButton('多日标定核查')
        self.review_button.clicked.connect(lambda:window.guarded(self.show_calibration_review))
        batch_controls.addWidget(self.review_button)
        self.scope=QCheckBox('只播放实车覆盖时段');self.scope.setChecked(True)
        self.scope.toggled.connect(window.sync_replay_range);batch_controls.addWidget(self.scope)
        layout.addLayout(batch_controls)
        self.coverage=QLabel();self.coverage.setWordWrap(True);layout.addWidget(self.coverage)
        self.provenance=QLabel('请选择已有仿真结果并载入实车样例或 CSV。');self.provenance.setWordWrap(True)
        layout.addWidget(self.provenance)
        self.frame_info=QLabel();self.frame_info.setWordWrap(True);layout.addWidget(self.frame_info)
        split=QSplitter(Qt.Orientation.Vertical);layout.addWidget(split,1)
        self.map=map_class();split.addWidget(self.map)
        self.metrics=QTabWidget();split.addWidget(self.metrics);split.setSizes([310,210])
        self.road_note,self.road_table=self.metric_page(make_table,'分路段行驶时间',
              ['路段／方向','实车 (s / m)','仿真 (s / m)','实车 (s/100 m)','仿真 (s/100 m)'])
        self.stop_note,self.stop_table=self.metric_page(make_table,'候车与停留位置',
              ['来源','开始（班次）','时长 (s)','位置','记录依据'])
        self.swap_note,self.swap_table=self.metric_page(make_table,'换电前后 SOC',
              ['来源','站点','前 SOC (%)','后 SOC (%)','前后时刻（班次）'])
        self.actual.currentIndexChanged.connect(lambda:window.guarded(self.match_current))
        self.sim.currentIndexChanged.connect(self.change_alignment)
        self.anchor.editingFinished.connect(self.change_alignment)
        self.clip_select.currentIndexChanged.connect(lambda n:window.guarded(lambda:self.view_clip(n)))

    def metric_page(self,make_table,title,headers):
        page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(5,4,5,4)
        note=QLabel();note.setWordWrap(True);layout.addWidget(note)
        table=make_table(headers);layout.addWidget(table,1)
        self.metrics.addTab(page,title)
        table.cellClicked.connect(lambda row,_:self.jump(table,row))
        return note,table

    def attach(self,mine):
        if self.batch and self.window.result['run_id']!=self.batch.spec['run_id']:self.clear_batch()
        if self.mine!=mine:self.matcher=None
        self.mine=mine;self.research=self.window.traffic_replay
        self.legacy=None if self.research else self.window.replay
        self.frames={};self.marker_labels={}
        self.map.load(mine)
        ids=self.research.vehicles if self.research else (self.legacy or {}).get('initial_trucks',{})
        previous=self.sim.currentText()
        self.sim.blockSignals(True);self.sim.clear();self.sim.addItems(ids)
        if previous in ids:self.sim.setCurrentText(previous)
        self.sim.blockSignals(False)
        self.anchor.setRange(0,max(0,self.window.replay_end_s/60))
        if self.tracks:self.match_current()

    @property
    def shift_anchor(self):
        return self.exact_anchor if self.exact_anchor is not None else self.anchor.value()*60

    def set_sample_anchor(self,seconds):
        self.exact_anchor=seconds
        self.anchor.setValue(seconds/60)

    def play_limits(self):
        if self.track and self.scope.isChecked():
            lower=self.shift_anchor
            upper=min(lower+self.track.times[-1],self.window.replay_end_s)
            if upper>lower:return lower,upper

    def clear_batch(self):
        self.batch=None
        self.sample_locations={}
        self.clip_select.blockSignals(True);self.clip_select.clear();self.clip_select.blockSignals(False)
        self.clip_select.setEnabled(False);self.summary_button.setEnabled(False)

    def select_archive(self,run_id):
        index=next((i for i,row in enumerate(self.window.rows) if row['run_id']==run_id),None)
        if index is None:raise ValueError('样例需要配套的「完整派车与返场」归档。请打开 V5 对照样例项目。')
        self.window.replay_mode.setCurrentIndex(0)
        self.window.run_select.setCurrentIndex(index)

    def load_batch(self):
        folder=ASSETS/'history_replay/batch'
        self.select_archive(read(folder/'index.json')['run_id'])
        if self.matcher is None:self.matcher=RoadMatcher(self.mine)
        if self.batch is None:
            self.batch=BatchEvidence(folder,self.matcher,self.research,self.mine,self.window.wait_model.events)
        evidence=read(ASSETS/'history_replay/review.json')
        self.sample_locations={(row[0],row[1]):row[3] for row in evidence['swaps'] if row[3]}
        self.clip_select.blockSignals(True);self.clip_select.clear()
        self.clip_select.addItems(clip.label for clip in self.batch.clips)
        self.clip_select.blockSignals(False)
        self.clip_select.setEnabled(True);self.summary_button.setEnabled(True)
        self.scope.setChecked(True)
        self.view_clip(0)

    def view_clip(self,index):
        if self.batch is None or index<0:return
        clip=self.batch.clips[index];spec=clip.spec
        self.tracks=clip.recordings;self.track=clip.track
        self.source=self.batch.spec['source']
        self.alignment='按地图上的附近站点选择归档片段，时钟对齐于实车 SOC 跃升与仿真换电完成。'
        self.actual.blockSignals(True);self.actual.clear();self.actual.addItems(self.tracks);self.actual.blockSignals(False)
        self.sim.blockSignals(True);self.sim.setCurrentText(spec['simulation']);self.sim.blockSignals(False)
        self.set_sample_anchor(spec['anchor_s'])
        self.window.tabs.setCurrentIndex(3);self.window.replay_views.setCurrentWidget(self)
        self.refresh_metrics()
        self.metrics.setCurrentIndex(2)
        self.window.seek_replay_time(spec['swap_s']+.01)
        QTimer.singleShot(0,self.focus_points)

    def show_batch_summary(self):
        if self.batch is None:return
        if self.batch_dialog:self.batch_dialog.deleteLater()
        from history_batch_ui import build_summary
        self.batch_dialog=build_summary(self)
        self.batch_dialog.show()
        return self.batch_dialog

    def show_calibration_review(self):
        data=read(ASSETS/'history_replay/review.json')
        archive=next((row for row in self.window.rows if row['run_id']==data['run_id']),None)
        project=self.window.project
        if archive is None or project is None:
            raise ValueError('请打开多日实车对照示例项目，以加载配套的仿真归档。')
        mine=project.model_dir(archive.get('mine_revision',0))/'mine.json'
        if sha(mine)!=data['mine_sha256'] or sha(project.path(archive['replay_file']))!=data['replay_sha256']:
            raise ValueError('核查数据与当前项目中的归档地图或回放不一致，请切换到多日实车对照示例项目。')
        if self.review_dialog:self.review_dialog.deleteLater()
        from history_review_ui import HistoryReview
        self.review_dialog=HistoryReview(self,data)
        self.review_dialog.show()
        return self.review_dialog

    def change_alignment(self):
        if self.sender() is self.anchor and abs(self.anchor.value()-self.shift_anchor/60)>.00501:self.exact_anchor=None
        self.alignment='实车起点按当前设定与仿真班次时钟对齐。'
        self.refresh_metrics()

    def load_demo(self):
        spec=read(ASSETS/'history_replay/sample.json')
        self.clear_batch()
        self.select_archive(spec['run_id'])
        self.sim.blockSignals(True);self.sim.setCurrentText(spec['vehicle']);self.sim.blockSignals(False)
        self.set_sample_anchor(spec['anchor_s'])
        self.alignment=spec['alignment']
        self.load_file(ASSETS/'history_replay/sample.csv',spec['source'])
        self.window.tabs.setCurrentIndex(3);self.window.replay_views.setCurrentWidget(self)
        self.metrics.setCurrentIndex(2)
        self.window.seek_replay_time(spec['start_s']+.01)
        QTimer.singleShot(0,self.focus_points)

    def load_file(self,path,source):
        if self.mine is None:raise ValueError('请先选择一个已有仿真结果。')
        tracks=read_tracks(path)
        self.clear_batch()
        self.tracks=tracks;self.source=source
        self.actual.blockSignals(True);self.actual.clear();self.actual.addItems(tracks);self.actual.blockSignals(False)
        self.match_current()

    def import_csv(self):
        name,_=QFileDialog.getOpenFileName(self,'导入实车 GPS/SOC','','CSV (*.csv)')
        if name:
            self.exact_anchor=None
            self.alignment='实车首个观测与所设仿真时刻对齐。'
            self.load_file(Path(name),Path(name).name)
            self.window.seek_replay_time(self.shift_anchor)
            self.focus_points()

    def match_current(self):
        readings=self.tracks.get(self.actual.currentText())
        self.track=None
        if self.mine and readings:
            if self.matcher is None:self.matcher=RoadMatcher(self.mine)
            self.track=TrackReplay(readings,self.matcher,self.mine)
        self.refresh_metrics()

    def refresh_metrics(self,*_):
        if not self.track or not self.sim.currentText():return
        t=self.track;vid=self.sim.currentText();lower=self.shift_anchor
        upper=min(lower+t.times[-1],self.window.replay_end_s)
        match_count=sum(choice is not None for choice in t.matches)
        moves=sum(sample.speed is not None and sample.speed>.3 for sample in t.samples)
        title=self.window.result.get('display_method','SS-AMBC')
        self.provenance.setText(f'{self.source} ｜ {t.label(0)} – {t.label(t.times[-1])} ｜ 移动点匹配 {match_count}/{moves}'
                                f' ｜ 仿真归档：{title}\n{self.alignment}')
        self.fill_roads(t,vid,lower,upper)
        self.fill_stops(t,vid,lower,upper)
        self.fill_swaps(t,vid,lower,upper)
        if self.window.replay_views.currentWidget() is self:self.window.sync_replay_range()
        self.render_frame(self.window.replay_time_s,self.frames)

    def fill_roads(self,track,vid,lower,upper):
        actual=observed_road_totals(track,0,upper-lower)
        model=traffic_road_totals(self.research,vid,lower,upper) if self.research else {}
        keys=sorted(actual.keys()|model.keys(),key=lambda k:(k not in actual or k not in model,k))
        keys=[key for key in keys if max(actual.get(key,[0,0])[1],model.get(key,[0,0])[1])>=5]
        def totals(value):
            return f'{value[0]:.1f} / {value[1]:.0f}' if value else '—'
        def pace(value):
            return f'{value[0]/value[1]*100:.1f}' if value else '—'
        self.fill(self.road_table,[(f'{key[0]} · {key[1].upper()}',totals(actual.get(key)),totals(model.get(key)),
                                   pace(actual.get(key)),pace(model.get(key))) for key in keys])
        road_by_id={r['id']:r for r in self.mine['roads']}
        self.jump_rows[self.road_table]=[(lower+actual[key][2] if key in actual else model[key][2],
                    road_by_id[key[0]]['geometry_lonlat']) for key in keys]
        both=sum(key in actual and key in model for key in keys)
        self.road_note.setText(f'同路段、同方向共有 {both} 条，排在前面。实车以连续移动观测估算，仿真取行驶事件。两侧覆盖距离可能不同。'
                              if self.research else '当前旧归档未提供逐路段的行驶时标，仿真列显示为空。')

    def fill_stops(self,track,vid,lower,upper):
        wait=[]
        for event in track.stops:
            if lower+event.start>=upper:continue
            wait.append((lower+event.start,event.point,('实车',replay_clock(lower+event.start),
                        f'{min(event.end,upper-lower)-event.start:.1f}',event.place,'低速停留 · 原因未判定')))
        for e in self.window.wait_model.events:
            if e.vehicle!=vid or e.end<=lower or e.start>=upper:continue
            begin=max(e.start,lower)
            wait.append((begin,None,('仿真',replay_clock(begin),f'{min(e.end,upper)-begin:.1f}',e.location,e.kind)))
        wait.sort(key=lambda item:item[0])
        self.fill(self.stop_table,[row[2] for row in wait])
        self.jump_rows[self.stop_table]=[(when,point) for when,point,_ in wait]
        for i,(_,point,_) in enumerate(wait):
            if point:self.stop_table.item(i,3).setToolTip(f'实车停留位置 GPS：{point[0]:.6f}, {point[1]:.6f}')
        self.stop_note.setText('实车低速持续 30 秒以上，标记实测停留位置。仿真侧采用已有等待记录。点击定位。')

    def fill_swaps(self,track,vid,lower,upper):
        swap=[]
        for s in track.swaps:
            before,after=lower+s.before_at,lower+s.after_at
            if after>upper:continue
            stamp=(track.start+timedelta(seconds=s.after_at)).isoformat(sep=' ',timespec='seconds')
            location=self.sample_locations.get((self.actual.currentText(),stamp),s.station)
            swap.append((after,s.point,('实车候选',location,f'{s.before:.1f}',f'{s.after:.1f}',
                                      f'{replay_clock(before)} → {replay_clock(after)}')))
        if self.research:
            timeline=self.research.service.get(vid)
            soc_index=self.research.soc.get(vid)
            for row in timeline.rows if timeline else []:
                end=row['end_s']
                if row['kind']!='swapping' or end is None or not lower<=end<=upper or not soc_index:continue
                soc=soc_index.at(end)
                if not soc or soc['reason']!='new_full_pack':continue
                swap.append((end,None,('仿真',row['resource'],f'{soc["before_soc"]:.1f}',f'{soc["after_soc"]:.1f}',
                                      f'{replay_clock(row["start_s"])} → {replay_clock(end)}')))
        elif self.legacy:
            for row in self.window.by_truck.get(vid,[]):
                end=row['end']*60
                if row['state']=='swapping' and lower<=end<=upper:
                    swap.append((end,None,('仿真',row['to'],f'{row["_soc_start"]:.1f}','100.0',
                                          f'{replay_clock(row["start"]*60)} → {replay_clock(end)}')))
        self.fill(self.swap_table,[row[2] for row in swap])
        self.jump_rows[self.swap_table]=[(when,point) for when,point,_ in swap]
        self.swap_note.setText('实车站点优先采用已核查的历史设施，其余显示地图近邻。仿真列来自归档换电事件。')

    def jump(self,table,row):
        when,location=self.jump_rows[table][row]
        self.window.seek_replay_time(when+.001)
        if isinstance(location,list):self.map.path(location,'#157e71')
        self.focus_points()

    def marker(self,key,point,color):
        if point is None:
            if key in self.map.vehicles:self.map.vehicles[key].hide()
            return
        self.map.truck(key,point,'')
        item=self.map.vehicles[key];item.setBrush(QBrush(QColor(color)));item.show()
        if key not in self.marker_labels:
            label=self.map.scene().addSimpleText(key)
            label.setParentItem(item);label.setPos(6,-21 if key=='实车' else 5);label.setBrush(QBrush(QColor(color)))
            label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations,True)
            self.marker_labels[key]=label

    def render_frame(self,seconds,vehicles):
        self.frames=vehicles
        if not self.track:return
        start=self.shift_anchor;end=start+self.track.times[-1];t=seconds-start
        if abs(seconds-end)<1e-7:t=self.track.times[-1]
        self.coverage.setText(f'实车在班次轴上的覆盖区间：{replay_clock(start)} – {replay_clock(end)}'
                              +(' ｜ 可在实车时段间切换' if self.batch else ''))
        reading=self.track.at(t)
        sim=self.frames.get(self.sim.currentText())
        self.marker('实车',reading[0] if reading else None,HISTORICAL)
        self.marker('仿真',sim['point'] if sim else None,SIMULATED)
        def soc(value):
            return '—' if value is None else f'{value:.1f}%'
        actual_text=f'实车 {self.actual.currentText()} · {self.track.label(t)} · SOC {soc(reading[2])}' if reading else (
            '实车 · 尚未进入采样区间' if seconds<start else
            '实车 · 已超出采样区间' if seconds>end else '实车 · 当前处于 GPS 采样断点')
        sim_text=f'仿真 {sim["id"]} · {sim["stateLabel"]} · SOC {soc(sim["soc"])}' if sim else '仿真 · 当前无车辆'
        self.frame_info.setText(f'<span style="color:{HISTORICAL}">●</span> {escape(actual_text)}　 '
                                f'<span style="color:{SIMULATED}">●</span> {escape(sim_text)}')

    def focus_points(self):
        points=[item.scenePos() for item in self.map.vehicles.values() if item.isVisible()]
        if not points:return
        x0,x1=min(p.x() for p in points),max(p.x() for p in points)
        y0,y1=min(p.y() for p in points),max(p.y() for p in points)
        margin=290 if self.batch else 120
        box=QRectF(x0-margin,y0-margin,x1-x0+2*margin,y1-y0+2*margin)
        self.map.fitInView(box,Qt.AspectRatioMode.KeepAspectRatio)
        self.map.centerOn(box.center())
        self.map._fit_on_resize=False
