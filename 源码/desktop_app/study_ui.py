"""Offline exploration of the archived November mine studies."""
import csv
import math
from collections import defaultdict
from statistics import mean

from PySide6.QtCore import Qt, QPointF, QUrl
from PySide6.QtGui import QColor, QBrush, QPen, QPainterPath, QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QLabel, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QSplitter,
    QGraphicsView, QGraphicsScene, QGraphicsItem, QFileDialog,
)

from core import ASSETS, read

ARCHIVE = ASSETS / 'study_archive'
CYCLE_NAMES = {
    'before': '加保护前', 'guard': '返场保护', 'flow': '窄路协调',
    'dispatch': '分批发车与电铲分流', 'full': '完整优化',
}
TRAFFIC_NAMES = {'reference': '参考设定', 'calendar': '路口日历',
                 'platoon': '有限同向放行', 'bay': '会车点'}
DELAY_FIELDS = ('loading_wait_truck_min', 'unloading_wait_truck_min',
                'swap_wait_truck_min', 'traffic_wait_truck_min', 'planned_launch_hold_truck_min')
ROAD_COLORS = {'1': '#d07829', '2': '#167888'}


def number(value, precision=1):
    if value is None or value == '':
        return '—'
    return f'{float(value):,.{precision}f}'


def note(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty('role', 'muted')
    return label


def table(headers):
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    widget.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    widget.setAlternatingRowColors(True)
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    widget.verticalHeader().hide()
    return widget


def fill(widget, rows):
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | (
                Qt.AlignmentFlag.AlignLeft if j == 0 else Qt.AlignmentFlag.AlignRight))
            widget.setItem(i, j, item)


def combo(items):
    box = QComboBox()
    for label, value in items:
        box.addItem(label, value)
    return box


class RoadMap(QGraphicsView):
    def __init__(self, data):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor('#f5f8fa'))
        self.setMinimumHeight(230)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        longitude, latitude = data['map_origin']
        self.origin = (longitude, latitude)
        self.factor = math.pi / 180 * data['map_radius']
        self.markers = []
        pen = QPen(QColor('#b7c7d3'), 1)
        pen.setCosmetic(True)
        for line in data['map_lines']:
            if not line:
                continue
            path = QPainterPath(QPointF(line[0][0], -line[0][1]))
            for x, y in line[1:]:
                path.lineTo(x, -y)
            self.scene().addPath(path, pen)
        self.bounds = self.scene().itemsBoundingRect().adjusted(-30, -30, 30, 30)
        self.scene().setSceneRect(self.bounds)

    def set_rows(self, rows):
        for marker in self.markers:
            self.scene().removeItem(marker)
        self.markers.clear()
        lon, lat = self.origin
        for row in rows:
            x = (float(row['longitude']) - lon) * self.factor * math.cos(math.radians(lat))
            y = (lat - float(row['latitude'])) * self.factor
            marker = self.scene().addEllipse(-3, -3, 6, 6, QPen(Qt.PenStyle.NoPen),
                                             QBrush(QColor(ROAD_COLORS[row['cluster']])))
            marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
            marker.setPos(x, y)
            marker.setToolTip(f"{row['block_id']} · C{row['cluster']} · {float(row['speed_median_mps'])*3.6:.1f} km/h")
            self.markers.append(marker)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.bounds, Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event):
        factor = 1.18 if event.angleDelta().y() > 0 else 1 / 1.18
        self.scale(factor, factor)
        event.accept()


class StudyWorkspace(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.current_export = {}
        self.data = None
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 13, 20, 16)
        heading = QLabel('研究实验')
        heading.setProperty('role', 'title')
        self.layout.addWidget(heading)
        self.layout.addWidget(note('2026 年 11 月 18—19 日 · 道路历史样本与煤剥混合情景 · 仿真采用三个探索种子'))
        self.layout.addWidget(note('按原实验工况查看配对结果、道路分型和费用敏感性。当前运营方案使用独立的正式计算口径。'))
        self.pages = QTabWidget()
        self.layout.addWidget(self.pages, 1)

    def load(self):
        if self.data is not None:
            return
        data = read(ARCHIVE / 'archive.json')
        if data['schema'] != 'mine-study-archive.v1':
            raise ValueError('研究归档版本不受支持')
        self.data = data
        from paper_cost import PAPER_DIR
        if (PAPER_DIR / 'campaign.json').is_file():
            from paper_cost_ui import PaperComparison
            self.paper_cost = PaperComparison(self.window)
            self.pages.addTab(self.paper_cost,'论文五策略与成本')
        self.build_cycle()
        self.build_traffic()
        self.build_road()
        self.build_cost()
        self.build_payload()
        self.build_sources()

    def page(self, title):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.pages.addTab(page, title)
        return layout

    def actions(self, layout, key, report=None):
        row = QHBoxLayout()
        if report:
            button = QPushButton('打开原报告')
            button.clicked.connect(lambda: self.open_report(report))
            row.addWidget(button)
        button = QPushButton('导出当前数据 CSV')
        button.clicked.connect(lambda: self.window.guarded(lambda: self.choose_export(key)))
        row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)

    def open_report(self, key):
        path = ARCHIVE / self.data['reports'][key]
        self.window.guarded(lambda: self.show_file(path))

    @staticmethod
    def show_file(path):
        if not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            raise ValueError('无法打开报告，请核对文件及系统的 Word 文档关联。')

    def choose_export(self, key):
        name, _ = QFileDialog.getSaveFileName(self, '导出研究数据', f'{key}_20261119.csv', 'CSV (*.csv)')
        if name:
            self.export(key, name)

    def export(self, key, path):
        records = self.current_export[key]
        if not records:
            raise ValueError('当前筛选没有数据。')
        headers = list(dict.fromkeys(field for record in records for field in record))
        with open(path, 'w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, headers)
            writer.writeheader()
            writer.writerows(records)

    def build_cycle(self):
        layout = self.page('派车与返场')
        layout.addWidget(note('100 辆矿车、10 台电铲、5 座换电站，每站 5 个周转名额。班次 1,260 min，换电到站和返场门槛均为 19% SOC。'))
        row = QHBoxLayout()
        row.addWidget(QLabel('配对种子'))
        self.cycle_seed = combo([('三个种子汇总', None)] + [(str(seed), seed) for seed in sorted({s for _, s in self.data['plan']['jobs']})])
        row.addWidget(self.cycle_seed)
        row.addStretch()
        layout.addLayout(row)
        self.cycle_summary = note('')
        layout.addWidget(self.cycle_summary)
        self.cycle_table = table(['版本', '采煤 t', '剥离 t', '合计 t', '返场车次', '回放通过',
                                  '最低返场 SOC %', '最低到站 SOC %'])
        layout.addWidget(self.cycle_table, 2)
        self.cycle_wait = table(['版本', '装载等待', '卸载等待', '换电等待', '道路超额', '计划发车', '合计'])
        layout.addWidget(note('班均累计时间（车·min）。合计包含计划发车等待，道路超额包含排队、跟驰和路口清空。'))
        layout.addWidget(self.cycle_wait, 2)
        waits = self.data['cycles']
        layout.addWidget(note(
            f"三个种子合计的单次换电等待 P95 为 {waits['flow']['waits']['swapping']['p95']:.2f} → "
            f"{waits['full']['waits']['swapping']['p95']:.2f} min。"
            f"S00077@102 单趟通行超额 P95 为 {waits['flow']['waits']['corridor']['p95']:.2f} → "
            f"{waits['full']['waits']['corridor']['p95']:.2f} min。"))
        self.actions(layout, 'dispatch', 'cycle')
        self.cycle_seed.currentIndexChanged.connect(self.refresh_cycle)
        self.refresh_cycle()

    def refresh_cycle(self):
        seed = self.cycle_seed.currentData()
        rows, delays, export_rows = [], [], []
        groups = {}
        for stage, group in self.data['cycles'].items():
            records = [row for row in group['rows'] if seed is None or row['seed'] == seed]
            summary = {key: mean(row[key] for row in records) for key in ('coal_tons', 'spoil_tons', 'total_tons', *DELAY_FIELDS)}
            summary['delay_total'] = sum(summary[field] for field in DELAY_FIELDS)
            groups[stage] = summary
            rows.append([CYCLE_NAMES[stage], *(number(summary[key]) for key in ('coal_tons', 'spoil_tons', 'total_tons')),
                         f"{sum(row['returned'] for row in records)}/{100*len(records)}",
                         f"{sum(row['audit_passed'] for row in records)}/{len(records)}",
                         *(number(min(row[key] for row in records), 2) for key in ('min_home_soc', 'min_swap_arrival_soc'))])
            delays.append([CYCLE_NAMES[stage], *(number(summary[key], 0) for key in (*DELAY_FIELDS, 'delay_total'))])
            for record in records:
                export_rows.append({'study': 'dispatch_cycle_20261119', 'stage': stage,
                    **{key: value for key, value in record.items() if not isinstance(value, (list, dict))}})
        full, prior = groups['full'], groups['flow']
        self.cycle_summary.setText(
            f"完整优化较窄路协调：采煤 {full['coal_tons']-prior['coal_tons']:+,.1f} t，"
            f"剥离 {full['spoil_tons']-prior['spoil_tons']:+,.1f} t。"
            f"累计等待及道路超额合计 {(full['delay_total']/prior['delay_total']-1):+.1%}，"
            f"其中道路超额 {full['traffic_wait_truck_min']-prior['traffic_wait_truck_min']:+,.0f} 车·min。")
        fill(self.cycle_table, rows)
        fill(self.cycle_wait, delays)
        self.current_export['dispatch'] = export_rows

    def build_traffic(self):
        layout = self.page('交通与窄路')
        row = QHBoxLayout()
        self.traffic_select = combo([('路口日历、同向放行与会车点', 'traffic'),
                                     ('两种交通设置下的返场保护', 'guard'),
                                     ('S00077@102 窄路协调', 'flow')])
        row.addWidget(self.traffic_select)
        row.addStretch()
        layout.addLayout(row)
        self.traffic_note = note('')
        layout.addWidget(self.traffic_note)
        self.traffic_table = table(['交通设置', '阶段', '种子', '总运量 t', '采煤 t', '剥离 t',
                                    '道路超额 车·min', '按时返场', '独立回放'])
        layout.addWidget(self.traffic_table, 1)
        row = QHBoxLayout()
        button = QPushButton('打开所选实验报告')
        button.clicked.connect(lambda: self.open_report(self.traffic_select.currentData()))
        row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.actions(layout, 'traffic')
        self.traffic_select.currentIndexChanged.connect(self.refresh_traffic)
        self.refresh_traffic()

    def refresh_traffic(self):
        mode = self.traffic_select.currentData()
        labels = {
            'traffic': '会车点较本组参考设置的道路超额时间减少 35.6%，总运量增加约 192 t，采煤减少约 215 t。路口日历和有限同向放行各有一次返场审计未通过。',
            'guard': '改用单独的返场能量上界，并在装载前复核。两种交通设置下均恢复全部返场，两个物料的平均运量均有所下降。',
            'flow': '同向放行组 S00077@102 入口等待 P95 由约 559 秒降到 143 秒。该指标是入口等待，晚一轮报告另有整段通行超额时间口径。',
        }
        self.traffic_note.setText(labels[mode])
        records = self.data[mode]
        items = []
        for record in records:
            passed = record.get('audit_passed', record.get('audited', '')).lower()
            stage = record.get('version', '交通方案对照')
            stage = {'before_guard':'加保护前', 'guard':'返场保护', 'flow':'窄路协调',
                     'archive':'加保护前', 'new':'返场保护'}.get(stage, stage)
            items.append([TRAFFIC_NAMES[record['arm']], stage, record['seed'],
                          *(number(record[key]) for key in ('total_tons', 'coal_tons', 'spoil_tons')),
                          number(record['traffic_wait_truck_min'], 0),
                          f"{record['returned']}/100", '通过' if passed in {'1', 'true'} else '未通过'])
        fill(self.traffic_table, items)
        self.current_export['traffic'] = [{'study': mode, **record} for record in records]

    def build_road(self):
        layout = self.page('道路分型')
        summary = self.data['cluster']
        coverage = self.data['coverage']['covered_matched_distance_fraction']
        layout.addWidget(note(f"两类共 {summary['unique_spatial_blocks']} 个空间块，"
                              f"{summary['retained_block_direction_load_rows']} 条方向与载荷记录，"
                              f"覆盖 {coverage:.1%} 的历史已匹配行驶距离。SOC 消耗为模型关联值，坡度缺失显示为 —。"))
        profiles = summary['profile']
        layout.addWidget(note(f"C1 的典型速度 {profiles['1']['speed_median_mps']*3.6:.1f} km/h、"
                              f"转弯角 {profiles['1']['turn_median_deg']:.1f}°。C2 分别为 "
                              f"{profiles['2']['speed_median_mps']*3.6:.1f} km/h 和 "
                              f"{profiles['2']['turn_median_deg']:.1f}°。分型依据历史速度、速度离散度和转弯角。"))
        row = QHBoxLayout()
        self.road_cluster = combo([('全部类别', None), ('C1 转弯特征较强', '1'), ('C2 转弯特征较弱', '2')])
        self.road_load = combo([('空重载合计', None), ('空载', 'empty'), ('重载', 'loaded')])
        for box in (self.road_cluster, self.road_load):
            row.addWidget(box)
            box.currentIndexChanged.connect(self.refresh_roads)
        row.addStretch()
        layout.addLayout(row)
        split = QSplitter(Qt.Orientation.Vertical)
        self.road_map = RoadMap(self.data)
        split.addWidget(self.road_map)
        self.road_table = table(['空间块', '类别', '方向', '载荷', '中位速度 km/h', '坡度 %', 'SOC百分点/km'])
        split.addWidget(self.road_table)
        split.setSizes([270, 150])
        layout.addWidget(split, 1)
        self.actions(layout, 'road_clusters', 'extensions')
        self.refresh_roads()

    def refresh_roads(self):
        cluster, load = self.road_cluster.currentData(), self.road_load.currentData()
        records = [row for row in self.data['roads']
                   if cluster in (None, row['cluster']) and load in (None, row['payload_state'])]
        self.road_map.set_rows(records)
        fill(self.road_table, [[r['block_id'], 'C'+r['cluster'], r['direction'],
                              '空载' if r['payload_state']=='empty' else '重载',
                              number(float(r['speed_median_mps'])*3.6), number(r['grade_pct'], 2),
                              number(r['modeled_soc_pp_per_km'], 3)] for r in records])
        self.current_export['road_clusters'] = records

    def build_cost(self):
        layout = self.page('载荷与轮胎')
        layout.addWidget(note('按旧轨迹复算分轴磨耗。费率、寿命、轴荷分配和坡度系数均为情景参数。'
                              '图表对比半载至有效满载，其中有效满载仍受车厢容积及质量上限约束。'))
        row = QHBoxLayout()
        self.cost_mode = combo([('普通双向道路', 'ordinary'), ('三处窄路', 'narrow'), ('自由通行参考', 'free')])
        self.cost_share = combo([('中心轴荷', 'central'), ('后组较轻', 'rear_light'), ('后组较重', 'rear_heavy')])
        self.cost_index = combo([(f'磨耗指数 {i}', i) for i in ('2', '1', '3')])
        self.cost_grade = combo([(f'坡度系数 {i}', i) for i in ('0.25', '0', '0.75')])
        records = self.data['tyres']
        for box, field in ((self.cost_mode, 'mode'), (self.cost_index, 'mass_exponent'), (self.cost_grade, 'grade_coefficient')):
            available = {r[field] for r in records}
            for index in range(box.count()-1, -1, -1):
                if box.itemData(index) not in available:
                    box.removeItem(index)
            for value in sorted(available - {box.itemData(i) for i in range(box.count())}):
                box.addItem(value, value)
        for box in (self.cost_mode, self.cost_share, self.cost_index, self.cost_grade):
            row.addWidget(box)
            box.currentIndexChanged.connect(self.refresh_costs)
        row.addStretch()
        layout.addLayout(row)
        self.cost_table = table(['装载比例', '窄路长度 m', '班次数', '前组磨耗 元/班',
                                 '后组磨耗 元/班', '条件成本 元/t'])
        layout.addWidget(self.cost_table, 1)
        a = self.data['tyre_assumptions']
        layout.addWidget(note(f"归档复核覆盖 {a['archived_runs']} 份轨迹，单胎情景价格 {a['price_cny']:,} 元、"
                              f"参考寿命 {a['life_h']:,} 小时。普通双向中心情景下，半载 6.026 元/t，"
                              "有效满载 4.102 元/t。公开设备燃油数据只作为载荷效应的旁证。"))
        self.actions(layout, 'tyre_cost', 'traffic')
        self.refresh_costs()

    def refresh_costs(self):
        records = [r for r in self.data['tyres']
                   if (r['mode'], r['share'], r['mass_exponent'], r['grade_coefficient'])
                   == (self.cost_mode.currentData(), self.cost_share.currentData(),
                       self.cost_index.currentData(), self.cost_grade.currentData())]
        groups = defaultdict(list)
        for record in records:
            groups[(float(record['fraction']), int(record['narrow_m']))].append(record)
        items = []
        for (fraction, length), group in sorted(groups.items()):
            items.append([f'{fraction:.0%}', length if self.cost_mode.currentData()!='ordinary' else '—', len(group),
                          *(number(mean(float(r[k]) for r in group), places)
                            for k, places in (('front_wear_cny', 0), ('rear_wear_cny', 0), ('conditional_cny_per_t', 3)))])
        fill(self.cost_table, items)
        self.current_export['tyre_cost'] = records

    def build_payload(self):
        layout = self.page('载荷与运量')
        payload = self.data['payload']
        layout.addWidget(note(f"载荷与交通耦合探索共 {payload['completed']} 次，"
                              f"独立回放通过 {payload['external_audits_passed']} 次。"
                              "同一装载比例下比较道路设置，条件费用采用原情景的费率。"))
        self.payload_table = table(['道路设置', '装载比例', '班次数', '采煤 t', '剥离 t', '合计 t',
                                    '道路超额 车·min', '条件成本 元/t'])
        layout.addWidget(self.payload_table, 1)
        modes = {'free': '自由通行参考', 'ordinary': '普通双向', 'narrow': '三处窄路'}
        rows = []
        for row in payload['groups']:
            road = modes[row['mode']]
            if row['mode'] == 'narrow':
                road += f" {row['narrow_m']} m"
            rows.append([road, f"{row['fraction']:.0%}", row['n_runs'],
                         *(number(row[k], p) for k, p in (
                             ('coal_tons_mean', 1), ('spoil_tons_mean', 1), ('total_tons_mean', 1),
                             ('traffic_wait_truck_min_mean', 0), ('conditional_cny_per_t_mean', 3)))])
        fill(self.payload_table, rows)
        external = self.data['external_payload']['marrviken']['full_vs_half']
        layout.addWidget(note(f"FORWARD 的 Marrviken 样本中，{external['n_scenario_pairs']} 组同名工况的"
                              f"满载与半载单位里程燃油比中位数为 {external['fuel_per_km_ratio_median']:.3f}。"
                              "该样本用于核对载荷效应的方向，车型和燃料口径与电动矿卡不同。"))
        self.current_export['payload_runs'] = self.data['payload_runs']
        self.actions(layout, 'payload_runs', 'extensions')

    def build_sources(self):
        layout = self.page('报告与来源')
        for key, name in self.data['reports'].items():
            button = QPushButton(name.removesuffix('.docx'))
            button.clicked.connect(lambda checked=False, report=key: self.open_report(report))
            layout.addWidget(button)
        layout.addWidget(note('来源摘要记录原归档路径和 SHA-256，可用导出文件核对。所有原报告均随软件分发。'))
        self.current_export['study_sources'] = [
            {'source': path, 'sha256': digest} for path, digest in self.data['sources'].items()
        ]
        self.actions(layout, 'study_sources')
        layout.addStretch()
