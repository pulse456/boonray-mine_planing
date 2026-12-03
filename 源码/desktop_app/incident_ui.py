from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QGridLayout, QLabel, QMessageBox, QSpinBox, QVBoxLayout)

from incident_plan import incident_targets, LABELS, validate_incidents


class IncidentDialog(QDialog):
    def __init__(self,mine,shift,existing,enabled_facilities,parent):
        super().__init__(parent)
        self.mine,self.shift=mine,shift
        self.setWindowTitle('可选故障与维修事件')
        layout=QVBoxLayout(self)
        intro=QLabel('勾选要模拟的事件。发生时刻可固定，也可在指定窗口内随机抽取。矿卡故障在目标道路有符合条件的车辆通过时触发。')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        grid=QGridLayout()
        grid.setColumnStretch(1,1)
        layout.addLayout(grid)
        for col,title in enumerate(('启用事件','道路或设施','最早 min','随机窗口 min','维修 min','发生概率')):
            grid.addWidget(QLabel(title),0,col)
        existing={row['kind']:row for row in existing}
        self.entries={}
        for index,(kind,label) in enumerate(LABELS.items(),1):
            row=existing.get(kind,{})
            enabled=QCheckBox(label)
            enabled.setChecked(bool(row))
            targets=QComboBox()
            for key,name in sorted(incident_targets(mine,kind).items()):
                if kind.endswith('_out') and key not in enabled_facilities:
                    continue
                targets.addItem(key+' · '+name if key!=name else key,key)
            targets.setMinimumContentsLength(20)
            targets.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            if row:
                targets.setCurrentIndex(targets.findData(row['target']))
            grid.addWidget(enabled,index,0)
            grid.addWidget(targets,index,1)
            controls={}
            starts=(30,45,55,60)
            durations=(12,20,25,35)
            for col,(key,low,high,default) in enumerate([
                    ('start_min',0,shift-1,starts[index-1]),('window_min',0,shift-1,15),
                    ('repair_min',1,240,durations[index-1]),('chance_pct',1,100,100)],2):
                widget=QSpinBox()
                widget.setRange(low,high)
                widget.setValue(row.get(key,default))
                if key=='chance_pct':
                    widget.setSuffix('%')
                controls[key]=widget
                grid.addWidget(widget,index,col)
            for widget in (targets,*controls.values()):
                widget.setEnabled(enabled.isChecked())
                enabled.toggled.connect(widget.setEnabled)
            self.entries[kind]=(enabled,targets,controls)
        note=QLabel('半幅受阻时，故障车辆方向暂停放行，对向保持原有通行规则。设施停运期间暂停新服务，已开始的作业完成后退出，维修结束再继续排队服务。')
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('应用事件')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        rows=[dict(kind=kind,target=targets.currentData(),**{key:w.value() for key,w in controls.items()})
              for kind,(enabled,targets,controls) in self.entries.items() if enabled.isChecked()]
        try:
            self.rows=validate_incidents(rows,self.mine,self.shift)
        except ValueError as error:
            QMessageBox.warning(self,'请检查故障配置',str(error))
            return
        self.accept()
