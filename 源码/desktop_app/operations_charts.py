"""Interactive charts backed by the matrix and by archived execution intervals."""
from statistics import mean

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QToolTip, QVBoxLayout, QWidget)


INK = '#23465f'
MUTED = '#60788c'
GRID = '#dfebf3'
BLUE = '#2369ae'
TEAL = '#168577'
ORANGE = '#c27735'
MISSING = '#788997'
COLORS = ('#377fb2', '#2da392', '#9a80c2', '#d18a40', '#cd6356', '#7d9aa8', '#557187', '#b8c6d2')


def paired_entries(control, candidate):
    """A chart only pairs whole, equally covered seed sets from one scenario."""
    before = {row['seed']: row for row in control['entries']}
    after = {row['seed']: row for row in candidate['entries']}
    if (not before or before.keys() != after.keys()
            or len(before) != len(control['entries']) or len(after) != len(candidate['entries'])
            or control['configuration'] != candidate['configuration']
            or any(row['audit'] is None or row['tonnes'] is None for row in (*before.values(), *after.values()))):
        return []
    return [(before[key], after[key]) for key in sorted(before)]


METRICS = (
    ('tonnes', '总运量', 't', True), ('coal', '采煤量', 't', True), ('spoil', '剥离量', 't', True),
    ('loading_wait', '装载等待', '车·min', False), ('waiting', '总等待', '车·min', False),
    ('swap_wait', '换电等待', '车·min', False), ('returned', '按时返场', '辆', True),
    ('arrival_soc', '最低到站 SOC', '百分点', True),
)


def measure(entry, metric):
    return entry[metric] if metric in entry else (entry.get('diagnostics') or {}).get(metric)


def number(value, digits=1):
    return '—' if value is None else f'{value:,.{digits}f}'


def select_cell(combo, key):
    # Qt's findData does not compare Python tuple keys consistently on Windows.
    combo.setCurrentIndex(next((i for i in range(combo.count()) if combo.itemData(i) == key), 0))


class InteractivePlot(QWidget):
    picked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hits = []
        self.setMouseTracking(True)

    def pick_at(self, point):
        return next((hit for hit in reversed(self.hits) if hit[0].contains(point)), None)

    def mouseMoveEvent(self, event):
        hit = self.pick_at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
        if hit:
            QToolTip.showText(event.globalPosition().toPoint(), hit[1], self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event):
        hit = self.pick_at(event.position())
        if hit and event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(hit[2])

    def painter(self):
        self.hits.clear()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(GRID)); p.setBrush(QColor('#ffffff'))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        p.setFont(self.font())
        return p


class ActivityStrip(InteractivePlot):
    def __init__(self, categories, totals, budget, parent=None):
        super().__init__(parent)
        self.rows = list(zip(categories, (totals[key] for key in categories), COLORS))
        self.budget = budget
        self.selected = None
        self.setFixedHeight(76)
        self.setAccessibleName('班次车时构成条 · 可选活动查看逐车明细')

    def choose(self, index):
        self.selected = index
        self.update()

    def paintEvent(self, event):
        p = self.painter()
        x, span = 14., self.width()-28.
        for i, (label, seconds, color) in enumerate(self.rows):
            width = span*seconds/self.budget if self.budget else 0
            p.fillRect(QRectF(x, 12, width, 24), QColor(color))
            if width >= 4 and i == self.selected:
                p.setPen(QPen(QColor(INK), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(x+1, 13, width-2, 22))
            self.hits.append((QRectF(x, 12, width, 24), f'{label}  {seconds/3600:,.2f} 车·h', i))
            x += width
            size = span/len(self.rows)
            position = 14+i*size
            p.fillRect(QRectF(position, 51, 9, 9), QColor(color))
            p.setPen(QColor(INK if i == self.selected else MUTED))
            p.drawText(QRectF(position+13, 42, size-13, 26), Qt.AlignmentFlag.AlignVCenter, label)
            self.hits.append((QRectF(position, 43, size, 25), f'{label}  {seconds/3600:,.2f} 车·h', i))


class MatrixPlot(InteractivePlot):
    def __init__(self):
        super().__init__()
        self.mode = 'tradeoff'
        self.rows = {}
        self.selected = None
        self.pairs = []
        self.measurement = METRICS[0]
        self.setMinimumHeight(330)
        self.setAccessibleName('方案运量与单位费用图、同种子逐班差值图')

    def paintEvent(self, event):
        p = self.painter()
        net = QRectF(95, 35, self.width()-142, self.height()-111)
        if self.mode == 'paired':
            self.deltas(p, net)
        else:
            self.costs(p, net)

    def message(self, p, chart, message):
        p.setPen(QColor(MUTED))
        p.drawText(chart, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, message)

    def costs(self, p, rect):
        points = [(key, row) for key, row in self.rows.items()
                  if row['tonnes'] is not None and row['cost'] is not None]
        if not points:
            self.message(p, rect, '当前数据没有可比的单位费用。可切换到逐班差值，或在项目内填写费率后重新打开矩阵。')
            return
        xs = [row['cost'] for _, row in points]
        ys = [row['tonnes'] for _, row in points]
        x_pad = .09*(max(xs)-min(xs)) or max(abs(xs[0])*.015, .005)
        y_pad = .10*(max(ys)-min(ys)) or max(abs(ys[0])*.005, 1)
        xmin, xmax = min(xs)-x_pad, max(xs)+x_pad
        ymin, ymax = min(ys)-y_pad, max(ys)+y_pad
        for j in range(6):
            x = rect.left()+rect.width()*j/5; y = rect.bottom()-rect.height()*j/5
            p.setPen(QColor(GRID))
            p.drawLine(QRectF(x, rect.top(), 0, rect.height()).topLeft(), QRectF(x, rect.top(), 0, rect.height()).bottomLeft())
            p.drawLine(QRectF(rect.left(), y, rect.width(), 0).topLeft(), QRectF(rect.left(), y, rect.width(), 0).topRight())
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(x-35, rect.bottom()+8, 70, 21), Qt.AlignmentFlag.AlignCenter, number(xmin+(xmax-xmin)*j/5, 3))
            p.drawText(QRectF(7, y-10, 80, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, number(ymin+(ymax-ymin)*j/5, 0))
        p.drawText(16, 24, '班均运输量 · t')
        p.drawText(QRectF(rect.left(), self.height()-37, rect.width(), 26), Qt.AlignmentFlag.AlignCenter, '单位费用 / t')
        for key, row in sorted(points, key=lambda point: point[0] == self.selected):
            x = rect.left()+rect.width()*(row['cost']-xmin)/(xmax-xmin)
            y = rect.bottom()-rect.height()*(row['tonnes']-ymin)/(ymax-ymin)
            good, n = row['counts']; complete = good == n and row.get('coverage', n) == n
            size = 16 if key == self.selected else 11
            p.setPen(QPen(QColor(INK if key == self.selected else '#ffffff'), 2))
            p.setBrush(QColor(BLUE if complete else ORANGE))
            p.drawEllipse(QRectF(x-size/2, y-size/2, size, size))
            hint = f"{row['label']} · {' / '.join(map(str,row['configuration']))}\n{number(row['tonnes'])} t，{number(row['cost'],4)} / t\n通过审计 {good}/{n}"
            self.hits.append((QRectF(x-9, y-9, 18, 18), hint, key))

    def deltas(self, p, rect):
        key, label, unit, up = self.measurement
        values = [(old['seed'], measure(new, key)-measure(old, key), old['audit'] and new['audit'])
                  for old, new in self.pairs if measure(old, key) is not None and measure(new, key) is not None]
        if not values:
            self.message(p, rect, '当前两组没有完整对应的同种子记录，或该指标未归档。')
            return
        extent = max(abs(delta) for _, delta, _ in values)*1.15 or 1.
        y_of = lambda value: rect.center().y()-rect.height()*value/(2*extent)
        for j in (-2,-1,0,1,2):
            mark = j*extent/2; y = y_of(mark)
            p.setPen(QPen(QColor('#94adbd' if j == 0 else GRID), 1.5 if j == 0 else 1))
            p.drawLine(QRectF(rect.left(), y, rect.width(), 0).topLeft(), QRectF(rect.left(), y, rect.width(), 0).topRight())
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(7, y-10, 80, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, number(mark))
        p.drawText(16, 24, f'{label}差值 · {unit}')
        width = rect.width()/len(values)
        for i, (seed, delta, audited) in enumerate(values):
            center = rect.left()+width*(i+.5)
            zero, height = y_of(0), y_of(delta)
            bar = QRectF(center-min(22,width*.32), min(height,zero)-(.8 if not delta else 0), min(44,width*.64), max(2,abs(height-zero)))
            color = MISSING if not audited or not delta else TEAL if (delta>0)==up else ORANGE
            p.fillRect(bar, QColor(color))
            p.setPen(QColor(MUTED))
            seed_label = str(seed) if len(values)<=8 else str(seed)[-3:]
            p.drawText(QRectF(center-width/2,rect.bottom()+7,width,21),Qt.AlignmentFlag.AlignCenter,seed_label)
            self.hits.append((QRectF(center-width/2,rect.top(),width,rect.height()+31),
                              f'{seed}\n{label} {delta:+,.2f} {unit}\n审计 '+('均通过' if audited else '含未通过'), seed))
        p.drawText(QRectF(rect.left(),self.height()-35,rect.width(),24),Qt.AlignmentFlag.AlignCenter,
                   '配对种子' if len(values)<=8 else '配对种子后 3 位')


class MatrixCharts(QDialog):
    def __init__(self, matrix):
        super().__init__(matrix)
        self.matrix = matrix
        self.setWindowTitle('方案图表 · '+matrix.source.currentText())
        self.resize(1050, 610)
        self.setMinimumSize(840, 490)
        self.setModal(True)
        self.plot = MatrixPlot()
        self.plot.rows = matrix.grid
        layout = QVBoxLayout(self)
        header = QLabel('方案图表'); header.setProperty('role','title'); layout.addWidget(header)
        self.scope = QLabel(matrix.note.text()); self.scope.setWordWrap(True); self.scope.setProperty('role','muted'); layout.addWidget(self.scope)
        controls = QHBoxLayout(); layout.addLayout(controls)
        self.mode = QComboBox(); self.mode.addItem('运量与单位费用','tradeoff'); self.mode.addItem('同种子逐班差值','paired')
        self.candidate = QComboBox(); self.baseline = QComboBox(); self.measurement = QComboBox()
        for item in METRICS:
            self.measurement.addItem(item[1], item)
        for key, row in matrix.grid.items():
            self.candidate.addItem(f"{row['label']} · {' / '.join(map(str,row['configuration']))}", key)
        current = (matrix.matrix.currentRow(),matrix.matrix.currentColumn())
        if getattr(matrix,'showing_validation',False):
            current=next(key for key,row in matrix.grid.items() if row['label']==matrix.validation_method)
        select_cell(self.candidate, current)
        for box in (self.mode,self.candidate,self.baseline,self.measurement):
            controls.addWidget(box)
        self.hint = QLabel(); self.hint.setWordWrap(True); layout.addWidget(self.hint)
        layout.addWidget(self.plot, 1)
        close = QPushButton('返回矩阵'); close.clicked.connect(self.close); layout.addWidget(close)
        self.mode.setCurrentIndex(0 if any(row['cost'] is not None for row in matrix.grid.values()) and not getattr(matrix,'showing_recovery',False) else 1)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.candidate.currentIndexChanged.connect(self.load_references)
        self.baseline.currentIndexChanged.connect(self.refresh)
        self.measurement.currentIndexChanged.connect(self.refresh)
        self.plot.picked.connect(self.inspect)
        self.load_references()

    def load_references(self,*_):
        selected = self.candidate.currentData()
        old = self.baseline.currentData()
        base = self.plot.rows.get(selected)
        self.baseline.blockSignals(True); self.baseline.clear()
        if base:
            for key, row in self.plot.rows.items():
                if key!=selected and paired_entries(row, base):
                    self.baseline.addItem('对照 '+row['label'],key)
        if self.baseline.count():
            select_cell(self.baseline, old)
        self.baseline.blockSignals(False)
        self.refresh()

    def refresh(self,*_):
        self.plot.mode = self.mode.currentData(); self.plot.measurement = self.measurement.currentData()
        self.plot.selected = self.candidate.currentData()
        pair_mode = self.plot.mode == 'paired'
        self.baseline.setVisible(pair_mode); self.measurement.setVisible(pair_mode)
        base = self.plot.rows.get(self.baseline.currentData()); selected = self.plot.rows.get(self.plot.selected)
        self.plot.pairs = paired_entries(base, selected) if base and selected else []
        if pair_mode and self.plot.pairs:
            key, label, unit, _ = self.plot.measurement
            changes = [measure(b,key)-measure(a,key) for a,b in self.plot.pairs if measure(a,key) is not None and measure(b,key) is not None]
            stats = f'平均 {mean(changes):+,.1f} {unit} · {len(changes)} 对。' if changes else '该指标未归档。'
            self.hint.setText(f'{selected["label"]}减{base["label"]} · {label}。{stats} 青色为指标改善，橙色为下降或等待增加，灰色为零差值或有未通过审计。点击班次可跳到矩阵。')
        elif pair_mode:
            self.hint.setText('逐班差值需要同一资源配置、同一场景、完整相同的种子。')
        else:
            self.hint.setText('横轴为归档所示单位费用，纵轴为班均运量。蓝色表示全部通过审计，橙色包含未通过或未完成运行。点击点可在矩阵查看。')
        self.plot.update()

    def inspect(self,payload):
        position = self.plot.selected if self.plot.mode=='paired' else payload
        if position not in self.matrix.grid:
            return
        self.matrix.matrix.setCurrentCell(*position)
        if self.plot.mode=='paired':
            for i in range(self.matrix.seeds.rowCount()):
                item = self.matrix.seeds.item(i,0)
                if item and item.text()==str(payload):
                    self.matrix.seeds.setCurrentCell(i,0)
                    self.matrix.seeds.scrollToItem(item)
                    break
        self.accept()
