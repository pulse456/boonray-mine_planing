"""Qt model for browsing saved waiting intervals without materializing every cell."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from replay_events import replay_clock


class WaitTableModel(QAbstractTableModel):
    headers = ('开始时刻', '结束时刻', '等待时长 (s)', '车辆', '起始类型', '相关路段／设施')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.events = []
        self.rows = []
        self.query = ''

    def set_events(self, events):
        self.events = sorted(events, key=lambda e: (e.start, e.vehicle))
        self.filter(self.query)

    def filter(self, query):
        self.query = query.strip().casefold()
        self.beginResetModel()
        self.rows = (
            [e for e in self.events if self.query in f'{e.vehicle} {e.kind} {e.location}'.casefold()]
            if self.query else self.events
        )
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return None

    def data(self, index, role):
        if not index.isValid():
            return None
        event = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return (replay_clock(event.start), replay_clock(event.end), f'{event.end-event.start:.1f}',
                    event.vehicle, event.kind, event.location)[index.column()]
        if role == Qt.ItemDataRole.ToolTipRole:
            return f'{event.vehicle} · {event.kind} · {event.location} · 点击定位到等待开始'
        return None
