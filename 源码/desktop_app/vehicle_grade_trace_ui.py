"""Read-only historical GPS overlays for the vehicle conditions map."""
from collections import Counter
from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QPolygonF

from core import ASSETS, read
from mine_editor import cut
from vehicle_conditions import road_fingerprint


GPS_COLORS = {'ab':'#2a6ba9','ba':'#ad528e'}
COMMON = '#d99226'
CORRECTED = '#16836d'


@lru_cache(maxsize=1)
def trace_archive():
    file=ASSETS/'vehicle_grade_trace_view.json'
    return read(file) if file.is_file() else {}


def map_path(points):
    path=QPainterPath()
    if points:
        path.moveTo(points[0][0],-points[0][1])
        for x,y in points[1:]:
            path.lineTo(x,-y)
    return path


class RoadTraceOverlay:
    def __init__(self,view):
        self.view=view
        self.items=[]
        self.entries={}
        self.junctions={}
        self.drawn_directions=()

    def load(self,mine):
        # Called after MapView clears its scene on a model change.
        self.items=[]
        data=trace_archive()
        roads=self.view.roads_by_id
        metadata=mine['metadata']
        compatible=(data.get('origin_lonlat')==metadata['origin_lonlat'] and
                    data.get('earth_radius_m')==metadata['earth_radius_m'])
        self.entries={key:entry for key,entry in data.get('roads',{}).items()
                      if compatible and key in roads and road_fingerprint(roads[key])==entry['fingerprint']}
        degree=Counter(node for road in roads.values() for node in (road['from'],road['to']))
        self.junctions={}
        for key in self.entries:
            road=roads[key]
            self.junctions[key]=[(name,point) for name,point,node in
                (('A 端路口',road['points_m'][0],road['from']),('B 端路口',road['points_m'][-1],road['to']))
                if degree[node]>=3]

    def add_path(self,path,color,width,z,title):
        pen=QPen(color,width)
        pen.setCosmetic(True)
        item=self.view.scene().addPath(path,pen)
        item.setZValue(z)
        item.setToolTip(title)
        self.items.append(item)

    def show(self,key,mode):
        for item in self.items:
            self.view.scene().removeItem(item)
        self.items=[]
        self.drawn_directions=()
        entry=self.entries.get(key)
        if not entry or mode=='off':
            return
        road=self.view.roads_by_id[key]
        audit=entry['audit']
        length=audit['length_m']
        interval=entry['comparison']['interval_m'] if entry['comparison'] else None
        adopted=audit['approved_local']
        corrected=adopted['interval_m'] if adopted else None
        for bounds,color,width,level,title in ((interval,COMMON,9,8,'共同区间'),
                                                (corrected,CORRECTED,5,9,'实际校正')):
            if bounds:
                a,b=bounds
                self.add_path(map_path(cut(road['points_m'],a/length,b/length)),QColor(color),width,level,
                              f'{title} · AB 里程 {a:g}–{b:g} m')
        ways=('ab','ba') if mode=='both' else (mode,)
        groups={way:QPainterPath() for way in ways}
        for _,way,_,samples in entry['traces']:
            if way in groups:
                groups[way].addPath(map_path([(x,y) for _,x,y,_ in samples]))
        for way,path in groups.items():
            if path.isEmpty():
                continue
            tint=QColor(GPS_COLORS[way])
            tint.setAlpha(143)
            self.add_path(path,tint,1.15,11,way.upper()+' 实车 GPS 轨迹')
        self.drawn_directions=tuple(way for way,path in groups.items() if not path.isEmpty())
        for title,(x,y) in self.junctions[key]:
            item=self.view.scene().addPolygon(
                QPolygonF([QPointF(0,-5),QPointF(5,0),QPointF(0,5),QPointF(-5,0)]),
                QPen(QColor('#ffffff'),1),QBrush(QColor('#324962')))
            item.setPos(x,-y)
            item.setZValue(18)
            item.setToolTip(title)
            item.setFlag(item.GraphicsItemFlag.ItemIgnoresTransformations,True)
            self.items.append(item)
            label=self.view.scene().addSimpleText(title)
            label.setPos(x,-y)
            label.setZValue(19)
            label.setFlag(label.GraphicsItemFlag.ItemIgnoresTransformations,True)
            self.items.append(label)
