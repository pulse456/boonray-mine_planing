"""Display the actual facility IDs and a matched expansion contrast."""
from PySide6.QtWidgets import (QComboBox,QDialog,QFormLayout,QHBoxLayout,QLabel,
                               QPushButton,QVBoxLayout)

from resource_decision import capacity_gain

RESOURCE_NAMES=('车辆','电铲','换电站','每站电池名额')


def configuration(values):
    return ' / '.join(map(str,values))


class CapacityDetails(QDialog):
    def __init__(self,matrix,row,unfiltered,names):
        super().__init__(matrix)
        self.setWindowTitle('设施与增容详情');self.setModal(True);self.resize(900,540)
        form=QVBoxLayout(self)
        title=QLabel('设施与增容详情');title.setProperty('role','title');form.addWidget(title)
        configuration_note=QLabel(f'{row["label"]} · {configuration(row["configuration"])}（车／铲／站／每站电池名额）')
        form.addWidget(configuration_note)
        controls=QHBoxLayout();form.addLayout(controls)
        controls.addWidget(QLabel('小配置对照'))
        self.baseline=QComboBox();controls.addWidget(self.baseline,1)
        pairs=[]
        for other in unfiltered:
            gain=capacity_gain(other,row)
            if gain is not None:
                steps=[b-a for a,b in zip(other['configuration'],row['configuration'])]
                pairs.append((sum(step>0 for step in steps),sum(steps),other,gain))
        pairs.sort(key=lambda pair:pair[:2])
        for _,_,other,gain in pairs:
            self.baseline.addItem(f'{other["label"]} · {configuration(other["configuration"])}')
        self.baseline_values=[(other,gain) for _,_,other,gain in pairs]
        if not pairs:
            self.baseline.addItem('暂无同策略、同种子且审计通过的较小配置');self.baseline.setEnabled(False)
        self.gain=QLabel();self.gain.setWordWrap(True);self.gain.setProperty('role','metric');form.addWidget(self.gain)
        self.changed=QLabel();self.changed.setWordWrap(True);form.addWidget(self.changed)
        lists=QHBoxLayout();form.addLayout(lists,1)
        self.facilities=[]
        for label in ('实际启用的电铲','实际启用的换电站'):
            column=QVBoxLayout();lists.addLayout(column,1);column.addWidget(QLabel(label))
            table=matrix.make_table(['设施编号','设施名称','与小配置对照']);column.addWidget(table,1);self.facilities.append(table)
        close=QPushButton('返回方案对比');close.clicked.connect(self.close);form.addWidget(close)
        self.baseline.currentIndexChanged.connect(self.render)
        self.row=row;self.names=names;self.fill=matrix.fill
        self.render()

    def render(self,*_):
        row=self.row
        other=None
        if self.baseline_values:
            other,gain=self.baseline_values[self.baseline.currentIndex()]
            splits='　'.join(f'{label} {gain[key]:+,.1f} t' for key,label in (('coal','采煤'),('spoil','剥离')) if key in gain)
            pct=f'（{gain["percent"]:+.2f}%）' if gain['percent'] is not None else ''
            self.gain.setText(f'班均运量变化 {gain["tonnes"]:+,.1f} t{pct}')
            changed='、'.join(f'{label} {a}→{b}' for label,a,b in zip(RESOURCE_NAMES,other['configuration'],row['configuration']) if a!=b)
            self.changed.setText(f'{changed}。{gain["count"]} 对同种子班次。{splits}')
        else:
            self.gain.setText('班均运量变化 —')
            self.changed.setText('仅比较相同策略、共同种子和相同场景中的完整归档。')
        for kind,table in zip(('shovels','stations'),self.facilities):
            ids=row.get('facilities',{}).get(kind,[])
            base=other.get('facilities',{}).get(kind,[]) if other else []
            self.fill(table,[(fid,self.names.get(fid,'—'),('已有' if fid in base else '新增') if base else '—') for fid in ids]
                      if ids else [('—','归档未提供完整名单','—')])
