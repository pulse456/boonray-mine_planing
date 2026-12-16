"""Cross-check archived replay exposure, the cost ledger and both versions of the paper."""
from math import isclose
from pathlib import Path
import sys
import traceback

from core import ASSETS, read, sha, write
from paper_cost import (CASES, FIXED, METHODS, REPRICE_DIR, VARIABLE, PaperArchive, default_rates, exposure,
                        facility_counts, paper_sensitivity, price, release_table, settings, summarize, validate)


def verify_paper_defaults(archive, document, reference):
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    def doc_text(node):
        return ''.join(t.text or '' for t in node.findall('.//w:t', ns))

    with ZipFile(document) as z:
        nodes = list(ET.fromstring(z.read('word/document.xml')).find('w:body', ns))
    i = next(i for i, node in enumerate(nodes) if node.tag.endswith('}p') and
             doc_text(node).startswith('表6  不同调度方法的单位运输成本'))
    data = [[doc_text(c) for c in row.findall('w:tc', ns)][2:] for row in nodes[i + 1].findall('w:tr', ns)[1:]]
    rows = archive.reprice(default_rates())
    current = summarize(rows)
    columns = ('fixed_cny_t', 'power_cny_t', 'tyre_cny_t', 'maintenance_cny_t', 'cny_t')
    for row, paper in zip(current, data, strict=True):
        assert [f'{row[key]:.4f}' for key in columns] == paper, (row['case'], row['method'])
    assert len(rows) == 200 and len(current) == 10
    assert all(isclose(row['fixed'], 318841.5343915344) for row in rows)
    for row in rows:
        assert [round(item['amount'], 8) for item in row['custom_charges']] == [52500., 7936.50793651]
    result = paper_sensitivity(archive)
    for row, expected in zip(result, reference['scenarios'], strict=True):
        assert row['case'] == expected['case'] and row['variable_scenario'] == expected['variable_level']
        assert { 'low_fixed': .75, 'base': 1, 'high_fixed': 1.25 }[row['fixed_scenario']] == expected['fixed_ratio']
        assert isclose(row['delta_percent'], expected['delta_percent'], abs_tol=1e-10)
    return dict(document=document.name, table6_cost_values=len(data) * len(columns),
                sensitive_comparisons=len(result), fixed_per_21h_shift=rows[0]['fixed'],
                table6=[dict(case=row['case'], method=row['method'], cny_t=row['cny_t']) for row in current])


def verify_custom(archive, baseline, p):
    rules = [dict(group='fixed', name='车辆保险', scope='truck', period='year', rate=6000),
             dict(group='variable', name='站点值守', scope='station', period='shift', rate=400),
             dict(group='variable', name='电铲配套人工', scope='shovel', period='hour', rate=80),
             dict(group='variable', name='排土点保洁', scope='dump', period='shift', rate=60),
             dict(group='variable', name='独立维修小组', scope='manual', period='shift', rate=50, quantity=3),
             dict(group='variable', name='道路保养', scope='distance', period='usage', rate=0.5)]
    p = {**p, 'working_days_per_year': 300, 'shifts_per_day': 2, 'custom_fees': rules}
    validate(p)
    reference = {case: facility_counts(read(archive.mine_path(case))) for case in CASES}
    updated = archive.reprice(p)
    for original, row in zip(baseline, updated, strict=True):
        assert (original['case'], original['method'], original['seed']) == (row['case'], row['method'], row['seed'])
        expected = [6000 * row['truck_count'] / 600, 400 * row['station_count'],
                    80 * row['shovel_count'] * row['shift_h'], 60 * reference[row['case']]['dump'], 150,
                    .5 * (row['empty_km'] + row['loaded_km'])]
        assert all(isclose(a['amount'], b) for a, b in zip(row['custom_charges'], expected, strict=True))
        assert isclose(row['battery_rent'], original['battery_rent'] * 330 / 600)
        assert isclose(row['variable'], original['variable'] + sum(expected[1:]))
        assert isclose(row['total'], row['fixed'] + row['variable'])
    sample = {**updated[0], 'truck_count': 130, 'station_count': 6, 'shovel_count': 12, 'tons': 0}
    expanded = price(sample, p)
    assert expanded['custom_charges'][0]['amount'] == 1300 and expanded['custom_charges'][1]['amount'] == 2400
    assert expanded['custom_charges'][2]['amount'] == 80 * 12 * sample['shift_h']
    assert expanded['cny_t'] is None and expanded['tyre_wear'] == updated[0]['tyre_wear']
    assert len(summarize(updated)) == 10
    for invalid in ({'working_days_per_year': 0}, {'working_days_per_year': 367}, {'shifts_per_day': 0},
                    {'custom_fees': [rules[0], rules[0]]}, {'custom_fees': [{**rules[1], 'rate': -5}]}):
        try:
            validate({**p, **invalid})
        except ValueError:
            pass
        else:
            raise AssertionError(invalid)
    return dict(checked_shifts=len(updated), fee_rules=len(rules), resource_scaling=True, zero_tonnage=True)


def verify_numbers(out, document=None, reference=None):
    archive = PaperArchive()
    ref = read(ASSETS / 'paper_cost_reference.json')
    p = settings()['base']
    expected_p = archive.root / REPRICE_DIR / '费用参数.json'
    assert sha(expected_p) == sha(ASSETS / 'paper_cost_settings.json')
    ledger = {(e['case'],e['method'],int(e['seed'])):e for e in archive.original_costs}
    mines = {}
    for case in CASES:
        path = archive.mine_path(case)
        assert sha(path) == archive.design['projects'][case]['model_sha256']
        mines[case] = read(path)
    rows, batches = [], {c: [] for c in CASES}
    keys = tuple(FIXED) + tuple(VARIABLE) + (
        'traction_grid_kwh', 'shovel_grid_kwh', 'tyres_front', 'tyres_rear', 'fixed', 'variable',
        'total', 'cny_t', 'variable_cny_t', 'empty_km', 'loaded_km', 'shovel_busy_h', 'empty_grade_km', 'loaded_grade_km',
    )
    max_delta = 0.
    for key, expected in ledger.items():
        case, method, seed = key
        result, replay = archive.run(key)
        spec = archive.design['projects'][case]
        assert result['model_sha256'] == spec['model_sha256'] and result['query_sha256'] == spec['query_sha256']
        assert result['replay_sha256'] == expected['replay_sha256']
        assert result['vehicle_load_specification']['payload_t'] == p['payload_t']
        derived = exposure(result, replay, mines[case], p['tyre_grade_reference_pct'])
        row = price(dict(case=case, method=method, seed=seed, **derived), p)
        for field in keys:
            value = float(expected[field])
            max_delta = max(max_delta, abs(row[field] - value))
            assert isclose(row[field], value, rel_tol=1e-12, abs_tol=1e-8), (key, field, row[field], value)
        if method == 'ssambc':
            batches[case].append(result['kpi'])
        rows.append(row)
    matrix = summarize(rows)
    baseline = archive.reprice(p)
    study = summarize(baseline)
    cost_table = ref['表10  空驶、换电与单位成本']['rows']
    components = ref['表13  分项单位运输成本（元/t）']['rows']
    assert len(matrix) == len(study) == 10
    release_values = release_table(batches)
    assert release_values == [r[1:] for r in ref['表10  SS-AMBC在两种工况下的批次释放统计']['rows'][1:]]
    results = []
    for row, ui_row, expected, split in zip(matrix, study, cost_table[1:], components[1:], strict=True):
        t10 = lambda r: [f"{r[k]:.{d}f}" for k,d in (('empty_km',1),('swaps',2),('variable_cny_t',4),('cny_t',4))]
        t13 = [f'{row[k]:.4f}' for k in ('fixed_cny_t','power_cny_t','tyre_cny_t','maintenance_cny_t','cny_t')]
        assert METHODS[row['method']] == expected[1] == split[1]
        assert row['n'] == 20 and t10(row) == t10(ui_row) == expected[2:] and t13 == split[2:]
        results.append(dict(case=CASES[row['case']], method=expected[1], variable_cny_t=t10(row)[2],
                            total_cny_t=t10(row)[3], matches=True))
    report = dict(passed=True, replay_records=len(rows), checked_fields_per_shift=len(keys),
                  max_abs_difference=max_delta, checked_cost_table_10_rows=10,
                  checked_cost_table_13_rows=10, checked_release_table_10_rows=len(release_values),
                  rows=results, custom_fees=verify_custom(archive, baseline, p), new_simulations=0)
    if document is not None:
        report['revised_paper'] = verify_paper_defaults(archive, document, read(reference))
    write(out, report)
    return report


def verify_ui(window, app, output):
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from paper_cost_ui import PROFILE, CostControls, CostDialog, export_cost
    try:
        window.resize(1460, 900)
        study = window.product.study
        window.tabs.setCurrentIndex(window.product.study_index)
        study.load()
        panel = study.paper_cost
        study.pages.setCurrentWidget(panel)
        QTest.qWait(220)
        assert panel.table.rowCount() == 10 and panel.table.item(0, 11).text() == '3.2568'
        assert panel.table.item(4, 1).text() == 'BA-AMBS' and panel.table.item(4, 11).text() == '2.8610'
        assert window.grab().save(str(output.parent / '论文五策略与成本.png'))
        panel.mode.setCurrentIndex(panel.mode.findData('sensitivity'))
        assert panel.table.rowCount() == 18 and panel.table.item(8, 6).text() == '-3.63'
        panel.mode.setCurrentIndex(panel.mode.findData('runs'))
        panel.case.setCurrentIndex(panel.case.findData('mixed'))
        panel.method.setCurrentIndex(panel.method.findData('ssambc'))
        panel.table.selectRow(0)
        assert panel.table.rowCount() == 20 and panel.replay_button.isEnabled()
        panel.replay()
        assert window.rerun_replay.result['parameters']['seed'] == 20885001
        window.close_rerun_replay()
        window.tabs.setCurrentIndex(2)
        assert window.result and window.detailed_cost_button.isEnabled()
        dialog = CostDialog(window, window.project, window.result)
        dialog.show()
        QTest.qWait(200)
        assert dialog.priced['fixed'] > 0 and dialog.priced['tyre_wear'] > 0
        assert {item['name'] for item in dialog.priced['custom_charges']} == {'车辆人工', '车辆保险'}
        assert dialog.grab().save(str(output.parent / '班次固定费用与轮胎明细.png'))
        default = dialog.priced['battery_rent']
        setting = dialog.controls.values['battery_rent_cny_pack_month']
        setting.setValue(setting.value()*2)
        dialog.recalculate()
        assert isclose(dialog.priced['battery_rent'], default*2)
        setting.setValue(setting.value()/2)
        assert dialog.controls.days.value() == 315 and dialog.controls.per_day.value() == 1
        dialog.controls.extras['fixed'].set_items([])
        dialog.controls.days.setValue(300)
        dialog.controls.per_day.setValue(2)
        assert dialog.pending.isVisible()
        def add_fee(group, name, scope, rate, period):
            fee_list = dialog.controls.extras[group]
            def enter():
                editor = QApplication.activeModalWidget()
                editor.name.setText(name)
                editor.scope.setCurrentIndex(editor.scope.findData(scope))
                editor.period.setCurrentIndex(editor.period.findData(period))
                editor.rate.setValue(rate)
                editor.confirm()
            QTimer.singleShot(60, enter)
            fee_list.edit()
            assert len(fee_list.items) == 1 and fee_list.items[0]['name'] == name
        add_fee('fixed', '车辆保险', 'truck', 6000, 'year')
        dialog.controls.setCurrentIndex(1)
        add_fee('variable', '站点值守', 'station', 400, 'shift')
        dialog.recalculate()
        assert not dialog.pending.isVisible()
        assert isclose(dialog.priced['battery_rent'], default * 315 / 600)
        assert isclose(dialog.priced['custom_fixed'], 10 * dialog.priced['truck_count'])
        assert isclose(dialog.priced['custom_variable'], 400 * dialog.priced['station_count'])
        assert export_cost(dialog.priced)['固定费用 · 车辆保险 / 元/班'] == dialog.priced['custom_fixed']
        profile = window.project.path(PROFILE)
        saved = profile.read_bytes() if profile.is_file() else None
        try:
            dialog.save_settings()
            restored = CostControls({**dialog.base, **read(profile)}).parameters()
            assert restored == dialog.controls.parameters()
        finally:
            if saved is None:
                profile.unlink(missing_ok=True)
            else:
                profile.write_bytes(saved)
        dialog.controls.setCurrentIndex(0)
        QTest.qWait(150)
        assert dialog.grab().save(str(output.parent / '自定义固定费用与年度班次.png'))
        dialog.controls.setCurrentIndex(1)
        QTest.qWait(150)
        assert dialog.grab().save(str(output.parent / '自定义可变费用与核算明细.png'))
        variable = dialog.controls.extras['variable']
        variable.table.selectRow(0)
        variable.remove()
        dialog.recalculate()
        assert dialog.priced['custom_variable'] == 0
        panel.params = dialog.controls.parameters()
        panel.rows = panel.archive.reprice(panel.params)
        panel.mode.setCurrentIndex(panel.mode.findData('custom'))
        assert panel.table.rowCount() == 20 and panel.table.item(0, 4).text() == '车辆保险'
        dialog.close()
        outcome = dict(passed=True, archive_replay=True, project_cost=True, setup_persistence=True,
                       archive_custom_fees=True, new_simulations=0)
    except Exception:
        outcome = dict(passed=False, error=traceback.format_exc())
    write(output, outcome)
    window.close()
    app.exit(0 if outcome['passed'] else 1)


if __name__ == '__main__':
    print(verify_numbers(*(Path(arg) for arg in sys.argv[1:])))
