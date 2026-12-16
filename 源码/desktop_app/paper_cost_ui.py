"""Cost settings and the archived five-strategy comparison."""
from csv import DictWriter

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from core import read, sha, write
from paper_cost import (BATCH_LABELS, CASES, FEE_GROUPS, FEE_PERIODS, FEE_SCOPES, FEE_USAGE, FIXED, PAPER_METHODS,
                        VARIABLE, PaperArchive, cost_calendar, default_rates, exposure, fee_unit,
                        item_column, paper_sensitivity, price, release_table, settings, summarize, validate,
                        validate_custom_fees)

PROFILE = 'profiles/fixed_variable_cost.json'
GROUPS = {
    '固定费用': {
        'asset_residual_fraction': '资产残值比例（0–1）',
        'body_asset_cny': '矿卡车体原值 / 元·辆⁻¹',
        'body_years': '车体折旧年限 / 年',
        'battery_rent_cny_pack_month': '电池月租 / 元·组⁻¹·月⁻¹',
        'shovel_asset_cny': '电铲原值 / 元·台⁻¹',
        'shovel_years': '电铲折旧年限 / 年',
        'shovel_standing_cny_h': '电铲固定运维 / 元·台⁻¹·h⁻¹',
        'station_asset_cny': '换电站原值 / 元·站⁻¹',
        'station_years': '换电站折旧年限 / 年',
        'station_standing_cny_h': '站点固定运维 / 元·站⁻¹·h⁻¹',
        'station_capacity_kva': '每站计费容量 / kVA',
        'capacity_cny_kva_month': '容量费率 / 元·kVA⁻¹·月⁻¹',
        'fixed_multiplier': '固定费用倍率（含自定义）',
    },
    '可变费用': {
        'electricity_cny_kwh': '电价 / 元·kWh⁻¹',
        'charge_efficiency': '充电效率（0–1）',
        'shovel_active_kw': '电铲装载功率 / kW',
        'shovel_idle_kw': '电铲待机功率 / kW',
        'non_tyre_maintenance_cny_km': '非轮胎维护 / 元·km⁻¹',
    },
    '轮胎磨耗': {
        'tyre_price_cny': '单胎价格 / 元',
        'tyre_life_h': '参考寿命 / h',
        'tyre_ref_kmh': '参考速度 / km·h⁻¹',
        'tyre_load_exponent': '轴载磨耗指数',
        'tyre_grade_coefficient': '坡度磨耗系数',
        'tyre_grade_reference_pct': '坡度参照 / %',
        'empty_front_share': '空载前轴占比（0–1）',
        'front_tyres': '前轴轮胎 / 条', 'rear_tyres': '后轴轮胎 / 条',
        'front_rated_t': '前轴额定载荷 / t', 'rear_rated_t': '后轴额定载荷 / t',
        'truck_empty_t': '整备质量 / t', 'payload_t': '额定载重 / t',
    },
}


def button(text, callback, layout):
    control = QPushButton(text)
    control.clicked.connect(callback)
    layout.addWidget(control)
    return control


def combo(values, layout):
    control = QComboBox()
    for title, key in values:
        control.addItem(title, key)
    layout.addWidget(control)
    return control


def money(value, digits=2):
    return '—' if value is None else f'{value:,.{digits}f}'


def export_csv(owner, rows, name):
    if not rows:
        return
    path, _ = QFileDialog.getSaveFileName(owner, '导出费用与运行数据', name, 'CSV (*.csv)')
    if path:
        with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
            writer = DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def export_cost(row):
    values = {k: v for k, v in row.items() if k not in ('custom_charges', 'facility_counts')}
    for item in row['custom_charges']:
        title = item_column(item)
        values.update({title + ' / 元/班': item['amount'], title + ' / 单价': item['rate'],
                       title + ' / 单位': item['unit'], title + ' / 计费数量': item['quantity'],
                       title + ' / 班次折算系数': item['factor'], title + ' / 费用倍率': item['multiplier']})
    return values


def project_rates(base, path):
    if not path.is_file():
        return base
    saved = read(path)
    rates = {**base, 'custom_fees': [], **saved}
    if 'working_days_per_year' not in saved and 'shifts_per_year' in saved:
        rates['working_days_per_year'], rates['shifts_per_day'] = cost_calendar(saved)
    return rates


class FeeEditor(QDialog):
    def __init__(self, parent, group, item, others):
        super().__init__(parent)
        self.setWindowTitle(('编辑' if item else '新增') + '自定义' + FEE_GROUPS[group])
        self.resize(490, 310)
        self.group, self.others = group, others
        form = QFormLayout(self)
        self.name = QLineEdit(item['name'] if item else '')
        self.name.setMaxLength(60)
        self.name.setPlaceholderText('例如：车辆保险' if group == 'fixed' else '例如：司机班次人工')
        form.addRow('费用名称', self.name)
        self.scope = QComboBox()
        choices = {**FEE_SCOPES, **(FEE_USAGE if group == 'variable' else {})}
        for key, (label, _) in choices.items():
            self.scope.addItem(label, key)
        self.scope.setCurrentIndex(self.scope.findData(item['scope'] if item else 'truck'))
        form.addRow('计费依据', self.scope)
        self.period = QComboBox()
        form.addRow('计费周期', self.period)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 1_000_000)
        self.quantity.setValue(item.get('quantity', 1) if item else 1)
        form.addRow('自填数量', self.quantity)
        self.rate = QDoubleSpinBox()
        self.rate.setDecimals(4)
        self.rate.setRange(0, 1e10)
        self.rate.setGroupSeparatorShown(True)
        self.rate.setValue(item['rate'] if item else 0)
        form.addRow('计费单价', self.rate)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        row = QHBoxLayout()
        row.addStretch()
        button('取消', self.reject, row)
        button('确认', self.confirm, row).setProperty('primary', True)
        form.addRow(row)
        self.scope.currentIndexChanged.connect(self.change_scope)
        self.period.currentIndexChanged.connect(self.update_unit)
        self.change_scope(item['period'] if item else ('year' if group == 'fixed' else 'shift'))

    def change_scope(self, preferred=None):
        previous = preferred if isinstance(preferred, str) else self.period.currentData()
        scope = self.scope.currentData()
        self.layout().setRowVisible(self.quantity, scope == 'manual')
        self.period.blockSignals(True)
        self.period.clear()
        if scope in FEE_USAGE:
            self.period.addItem('按班次实际用量', 'usage')
        else:
            for key, title in FEE_PERIODS.items():
                self.period.addItem(title, key)
        index = self.period.findData(previous)
        self.period.setCurrentIndex(index if index >= 0 else max(0, self.period.findData('shift')))
        self.period.setEnabled(self.period.count() > 1)
        self.period.blockSignals(False)
        self.update_unit()

    def update_unit(self):
        scope, period = self.scope.currentData(), self.period.currentData()
        self.rate.setSuffix('  ' + fee_unit(scope, period))
        rules = {'year': '单价 × 计费数量 ÷ 年度计费班次', 'month': '单价 × 计费数量 × 12 ÷ 年度计费班次',
                 'shift': '单价 × 计费数量', 'hour': '单价 × 计费数量 × 计划班长',
                 'usage': '单价 × 本班实际记录的用量'}
        note = rules[period]
        if scope in ('truck', 'shovel', 'station', 'battery'):
            note += '。数量取自所选班次的资源配置。'
        elif scope in ('receiving', 'dump', 'parking'):
            note += '。数量取自该班次保存的矿场地图。'
        self.hint.setText(note)

    def confirm(self):
        self.item = dict(group=self.group, name=self.name.text().strip(), scope=self.scope.currentData(),
                         period=self.period.currentData(), rate=self.rate.value())
        if self.item['scope'] == 'manual':
            self.item['quantity'] = self.quantity.value()
        try:
            validate_custom_fees([*self.others, self.item])
        except ValueError as exc:
            QMessageBox.warning(self, '请检查费用设置', str(exc))
            return
        self.accept()


class CustomFees(QGroupBox):
    changed = Signal()

    def __init__(self, group):
        from ui import table
        super().__init__('自定义' + FEE_GROUPS[group])
        self.group = group
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        button('新增费用…', lambda: self.edit(), row).setProperty('primary', True)
        self.edit_button = button('编辑', self.edit_selected, row)
        self.remove_button = button('移除', self.remove, row)
        row.addStretch()
        layout.addLayout(row)
        self.table = table(['费用名称', '单价', '计费依据'])
        self.table.setSelectionMode(self.table.SelectionMode.SingleSelection)
        self.table.setMinimumHeight(145)
        layout.addWidget(self.table)
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.table.cellDoubleClicked.connect(lambda row, _: self.edit(row))
        self.set_items([])

    def set_items(self, items):
        from ui import fill
        self.items = [dict(item) for item in items if item['group'] == self.group]
        choices = {**FEE_SCOPES, **FEE_USAGE}
        fill(self.table, [(i['name'], f"{i['rate']:,.4f}".rstrip('0').rstrip('.') + ' ' + fee_unit(i['scope'], i['period']),
                           choices[i['scope']][0] + (f"（{i['quantity']}）" if i['scope'] == 'manual' else ''))
                          for i in self.items])
        self.table.clearSelection()
        self.update_actions()

    def selected_row(self):
        rows = self.table.selectedItems()
        return rows[0].row() if rows else -1

    def update_actions(self):
        selected = 0 <= self.selected_row() < len(self.items)
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)

    def edit_selected(self):
        self.edit(self.selected_row())

    def edit(self, index=-1):
        items = self.items.copy()
        item = items.pop(index) if index >= 0 else None
        dialog = FeeEditor(self, self.group, item, items)
        if dialog.exec():
            items.insert(index if index >= 0 else len(items), dialog.item)
            self.set_items(items)
            self.changed.emit()

    def remove(self):
        index = self.selected_row()
        if index >= 0:
            self.set_items(self.items[:index] + self.items[index + 1:])
            self.changed.emit()


class ShiftsPerDay(QDoubleSpinBox):
    def textFromValue(self, value):
        text = super().textFromValue(value)
        point = self.locale().decimalPoint()
        return text.rstrip('0').rstrip(point) if point in text else text


class CostControls(QTabWidget):
    changed = Signal()

    def __init__(self, values, paper=False):
        super().__init__()
        self.values = {}
        self.extras = {}
        for name, fields in GROUPS.items():
            pane = QWidget()
            section = QVBoxLayout(pane)
            if name == '固定费用':
                section.addWidget(self.calendar())
            group = next((k for k, v in FEE_GROUPS.items() if v == name), None)
            if group:
                custom = CustomFees(group)
                custom.changed.connect(self.changed)
                self.extras[group] = custom
                section.addWidget(custom)
            built_in = QGroupBox('内置参数') if group else QWidget()
            form = QFormLayout(built_in)
            for key, label in fields.items():
                entry = QDoubleSpinBox()
                entry.setDecimals(4)
                entry.setRange(0, 1e10)
                entry.setKeyboardTracking(False)
                entry.valueChanged.connect(self.changed)
                if paper and key in {'tyre_grade_reference_pct', 'truck_empty_t', 'payload_t'}:
                    entry.setEnabled(False)
                self.values[key] = entry
                form.addRow(label, entry)
            section.addWidget(built_in)
            section.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(pane)
            self.addTab(scroll, name)
        self.set_values(values)

    def calendar(self):
        box = QGroupBox('班次折算')
        form = QFormLayout(box)
        self.days = QSpinBox()
        self.days.setRange(1, 366)
        self.per_day = ShiftsPerDay()
        self.per_day.setDecimals(8)
        self.per_day.setRange(0.00000001, 1_000_000)
        self.days.setKeyboardTracking(False)
        self.per_day.setKeyboardTracking(False)
        self.annual = QLabel()
        form.addRow('年工作天数', self.days)
        form.addRow('每日计费班次', self.per_day)
        form.addRow('年度计费班次', self.annual)
        for control in (self.days, self.per_day):
            control.valueChanged.connect(self.update_calendar)
        return box

    def update_calendar(self):
        self.annual.setText(f'{self.days.value() * self.per_day.value():,.4f}'.rstrip('0').rstrip('.') + ' 班')
        self.changed.emit()

    def set_values(self, values):
        days, per_day = cost_calendar(values)
        self.days.setValue(days)
        self.per_day.setValue(per_day)
        for key, ctl in self.values.items():
            ctl.setValue(values.get(key, 1))
        for editor in self.extras.values():
            editor.set_items(values.get('custom_fees', ()))
        self.update_calendar()

    def parameters(self):
        values = {key: entry.value() for key, entry in self.values.items()}
        days, per_day = self.days.value(), self.per_day.value()
        values.update(working_days_per_year=days, shifts_per_day=per_day, shifts_per_year=days * per_day,
                      custom_fees=[dict(item) for editor in self.extras.values() for item in editor.items])
        validate(values)
        return values


class CostDialog(QDialog):
    def __init__(self, window, project, result):
        from ui import table
        super().__init__(window)
        self.window, self.project, self.result = window, project, result
        self.setWindowTitle('固定与可变费用 · 班次核算')
        self.resize(1000, 690)
        self.base = default_rates()
        spec = result.get('vehicle_load_specification', {})
        self.base.update(truck_empty_t=spec.get('curb_t', 58), payload_t=spec.get('payload_t', 87))
        defaults = project_rates(self.base, project.path(PROFILE))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('电池按随车包与站内周转包计月租。换电作业计入站点固定运维。费率为测算情景。'))
        row = QHBoxLayout()
        self.controls = CostControls(defaults)
        row.addWidget(self.controls, 1)
        column = QVBoxLayout()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        column.addWidget(self.summary)
        self.pending = QLabel('费用参数已修改，请重算或保存。')
        self.pending.hide()
        column.addWidget(self.pending)
        self.controls.changed.connect(self.pending.show)
        self.detail = table(['费用项目', '元/班', '计费依据'])
        column.addWidget(self.detail, 1)
        row.addLayout(column, 1)
        layout.addLayout(row, 1)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        button('恢复论文基准', lambda: self.controls.set_values(self.base), actions)
        button('重算费用', lambda: window.guarded(self.recalculate), actions)
        button('保存本项目费率', lambda: window.guarded(self.save_settings), actions)
        button('导出分项 CSV', lambda: window.guarded(self.export), actions)
        button('关闭', self.close, actions)
        self.evidence = {}
        self.recalculate()

    def recalculate(self):
        from ui import fill
        values = self.controls.parameters()
        reference = values['tyre_grade_reference_pct']
        if reference not in self.evidence:
            model = self.project.model_dir(self.result.get('mine_revision', 0)) / 'mine.json'
            if self.result.get('mine_model_sha256') and sha(model) != self.result['mine_model_sha256']:
                raise ValueError('所选运行的矿场快照摘要不一致')
            self.evidence[reference] = exposure(self.result, self.project.path(self.result['replay_file']),
                                                read(model), reference)
        self.priced = price(self.evidence[reference], values)
        self.summary.setText(f"固定 {money(self.priced['fixed'])} 元　可变 {money(self.priced['variable'])} 元\n"
                             f"合计 {money(self.priced['total'])} 元　单位总成本 {money(self.priced['cny_t'], 4)} 元/t\n"
                             f"年度折算 {self.priced['shifts_per_year']:g} 班")
        rows = []
        for group, names in (('fixed', FIXED), ('variable', {**VARIABLE, 'tyres_front': '其中前轴轮胎',
                                                            'tyres_rear': '其中后轴轮胎'})):
            rows.extend((title, money(self.priced[key]), FEE_GROUPS[group]) for key, title in names.items())
            for item in self.priced['custom_charges']:
                if item['group'] != group:
                    continue
                period = item['period']
                shift_text = f"÷ {self.priced['shifts_per_year']:g} 班"
                rules = {'year': shift_text, 'month': '× 12 ' + shift_text,
                         'hour': f"× {self.priced['shift_h']:g} h"}
                qty = f"数量 {item['quantity']:,.2f}".removesuffix('.00')
                basis = (qty + ' ' + rules.get(period, '')).strip()
                if item['multiplier'] != 1:
                    basis += f" × {item['multiplier']:g}"
                rows.append((f"{item['name']}（{FEE_GROUPS[group]}）", money(item['amount']), basis))
        fill(self.detail, rows)
        for row in range(self.detail.rowCount()):
            cell = self.detail.item(row, 2)
            cell.setToolTip(cell.text())
        self.pending.hide()

    def save_settings(self):
        self.recalculate()
        write(self.project.path(PROFILE), self.controls.parameters())

    def export(self):
        self.recalculate()
        export_csv(self, [{'run_id': self.result['run_id'], **export_cost(self.priced)}], '班次固定与可变费用.csv')


class PaperComparison(QWidget):
    def __init__(self, window):
        from ui import table
        super().__init__()
        self.window = window
        self.archive = PaperArchive()
        self.scenarios = settings()
        self.base = default_rates()
        self.params = dict(self.base)
        self.rows = self.archive.reprice(self.params)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('BA-AMBS 论文对照　两种工况 × 五种策略 × 20 个配对班次　87 t/趟'))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.case = combo([('全部工况', None)] + [(v, k) for k, v in CASES.items()], actions)
        self.method = combo([('全部策略', None)] + [(v, k) for k, v in PAPER_METHODS.items()], actions)
        self.mode = combo([('单位成本汇总', 'summary'), ('逐班费用与运行结果', 'runs'),
                           ('自定义费用分项', 'custom'),
                           ('BA-AMBS 批次释放', 'batches'),
                           ('论文费率敏感性', 'sensitivity')], actions)
        button('分项费率设置', self.configure, actions)
        self.replay_button = button('打开所选班次回放', lambda: window.guarded(self.replay), actions)
        button('导出当前表 CSV', lambda: window.guarded(self.export), actions)
        self.sensitivity = paper_sensitivity(self.archive)
        batch_kpis = {case: [self.archive.run((case,'ssambc',s))[0]['kpi'] for s in self.archive.design['seeds']]
                      for case in CASES}
        self.batch_rows = [dict(zip(('指标', *CASES.values()), (label, *values)))
                           for label, values in zip(BATCH_LABELS, release_table(batch_kpis), strict=True)]
        self.table = table([])
        self.table.setSelectionBehavior(self.table.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self.update_replay_button)
        self.table.cellDoubleClicked.connect(lambda *_: self.replay_button.click())
        layout.addWidget(self.table, 1)
        self.info = QLabel()
        layout.addWidget(self.info)
        for control in (self.case, self.method, self.mode):
            control.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def configure(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('五策略成本复核 · 分项参数')
        dialog.resize(610, 710)
        layout = QVBoxLayout(dialog)
        row = QHBoxLayout()
        layout.addLayout(row)
        fixed = combo([('基准固定费', 'base'), ('较低固定费', 'low_fixed'), ('较高固定费', 'high_fixed')], row)
        variable = combo([('基准可变费', 'base'), ('较低可变费', 'low_variable'), ('较高可变费', 'high_variable')], row)
        form = CostControls(self.params, paper=True)
        layout.addWidget(form, 1)
        def preset():
            overrides = lambda name: self.scenarios[name] if name != 'base' else {}
            kept = dict(working_days_per_year=form.days.value(), shifts_per_day=form.per_day.value(),
                        custom_fees=[item for editor in form.extras.values() for item in editor.items])
            form.set_values({**self.base, **overrides(fixed.currentData()),
                             **overrides(variable.currentData()), **kept})
        fixed.currentIndexChanged.connect(preset)
        variable.currentIndexChanged.connect(preset)
        project = self.window.project
        profile = project.path(PROFILE) if project else None
        if profile and profile.is_file():
            def import_profile():
                values = project_rates(self.base, profile)
                values.update({k: self.base[k] for k in ('tyre_grade_reference_pct', 'truck_empty_t', 'payload_t')})
                form.set_values(values)
            button('载入本项目费率', lambda: self.window.guarded(import_profile), row)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        def reset():
            for selector in (fixed, variable):
                selector.blockSignals(True)
                selector.setCurrentIndex(0)
                selector.blockSignals(False)
            form.set_values(self.base)
        button('恢复论文基准', reset, actions)
        def apply():
            params = form.parameters()
            rows = self.archive.reprice(params)
            self.params, self.rows = params, rows
            self.refresh()
            dialog.accept()
        button('应用并重算 200 班次', lambda: self.window.guarded(apply), actions)
        button('取消', dialog.reject, actions)
        dialog.exec()

    def refresh(self):
        from ui import fill
        case, method, mode = self.case.currentData(), self.method.currentData(), self.mode.currentData()
        rows = [r for r in self.rows if (case is None or r['case'] == case) and (method is None or r['method'] == method)]
        self.keys = []
        if mode == 'summary':
            data = summarize(rows)
            columns = [('n','班次',0), ('tons','运量 t',1), ('empty_km','空驶 km',1), ('swaps','换电 次',2),
                       ('fixed_cny_t','固定 元/t',4), ('power_cny_t','电量 元/t',4),
                       ('tyre_cny_t','轮胎 元/t',4), ('maintenance_cny_t','非轮胎维护 元/t',4),
                       ('variable_cny_t','可变合计 元/t',4), ('cny_t','总成本 元/t',4)]
            header = ['工况','方法'] + [label for _, label, _ in columns]
            cells = [(CASES[r['case']], PAPER_METHODS[r['method']], *(money(r[k], d) for k, _, d in columns)) for r in data]
            self.info.setText('每班按运量计算元/吨，再对班次等权平均。' +
                              ('已计入自定义费用，可切换查看分项。' if self.params.get('custom_fees') else '') +
                              f" 年工作 {self.params['working_days_per_year']} 天，每天 {self.params['shifts_per_day']:g} 班。")
        elif mode == 'runs':
            data, cells = [], []
            header = ['工况','方法','种子','运量 t','合计等待 车·min','最低到站 SOC %','回放审计',
                      '固定 元','可变 元','轮胎 元','合计 元/t']
            for r in rows:
                key = r['case'], r['method'], int(r['seed'])
                original = self.archive.by_key[key]
                waiting = sum(float(original[k]) for k in ('load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min'))
                soc = float(original['swap_arrival_soc_min_pct'])
                audited = original['audit_pass'] == original['physical_audit_pass'] == 'True'
                self.keys.append(key)
                data.append({**original, **export_cost(r), 'total_wait_min': waiting,
                             'arrival_soc_min_pct': soc, 'audited': audited})
                cells.append((CASES[key[0]], PAPER_METHODS[key[1]], str(key[2]), money(r['tons'], 0), money(waiting, 1),
                              money(soc), '通过' if audited else '未通过', money(r['fixed']), money(r['variable']),
                              money(r['tyre_wear']), money(r['cny_t'], 4)))
            self.info.setText(f'当前 {len(rows)} 个班次。双击班次打开该次原始回放。')
        elif mode == 'custom':
            header = ['工况', '方法', '种子', '费用类别', '费用名称', '计费数量', '单价', '班次费用 元']
            data, cells = [], []
            for r in rows:
                for item in r['custom_charges']:
                    self.keys.append((r['case'], r['method'], int(r['seed'])))
                    row = (CASES[r['case']], PAPER_METHODS[r['method']], int(r['seed']), FEE_GROUPS[item['group']], item['name'],
                           money(item['quantity'], 2), f"{money(item['rate'], 4)} {item['unit']}", money(item['amount']))
                    cells.append(row)
                    data.append(dict(zip(header, row)))
            self.info.setText('双击费用行可查看该班次的原始回放。' if data else '当前费率没有自定义项目。')
        elif mode == 'batches':
            header = ['指标'] + ([CASES[case]] if case else list(CASES.values()))
            data = [{key:r[key] for key in header} for r in self.batch_rows]
            cells = [tuple(r.values()) for r in data]
            self.info.setText('根据两种工况各 20 个 BA-AMBS 班次汇总。')
        else:
            data = [r for r in self.sensitivity if case is None or case == r['case']]
            fixed = {'low_fixed':'较低','base':'基准','high_fixed':'较高'}
            variable = {'low_variable':'较低','base':'基准','high_variable':'较高'}
            header = ['工况','固定费率','可变费率','固定 元/班','BA-AMBS 元/t','ALNS 元/t','相对差 %']
            cells = [(CASES[r['case']], fixed[r['fixed_scenario']], variable[r['variable_scenario']],
                      *(money(r[k], d) for k, d in (('fixed_total',2),('ba_ambs',4),('alns',4),('delta_percent',2))))
                     for r in data]
            self.info.setText('成本更新稿的九组费率情景。固定费用倍率同时用于车辆人工和保险。')
        self.data = data
        self.table.setColumnCount(len(header))
        self.table.setHorizontalHeaderLabels(header)
        fill(self.table, cells)
        self.update_replay_button()

    def update_replay_button(self):
        self.replay_button.setEnabled(0 <= self.table.currentRow() < len(self.keys))

    def replay(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.keys):
            self.archive.open_replay(self.window, self.keys[row])

    def export(self):
        export_csv(self, self.data, '论文五策略成本与实验结果.csv')
