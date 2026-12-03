"""Tables for the archived multi-vehicle comparison."""
from statistics import median

from PySide6.QtWidgets import QDialog, QHeaderView, QLabel, QTabWidget, QVBoxLayout, QWidget, QPushButton


def build_summary(panel):
    batch=panel.batch
    dialog=QDialog(panel)
    dialog.setWindowTitle('多车多时段对照汇总')
    dialog.resize(1130,640)
    layout=QVBoxLayout(dialog)
    title=QLabel(f'{batch.vehicles} 辆实车  /  {batch.periods} 个时段  /  {len(batch.clips)} 个配对片段  /  {batch.points:,} 个 GPS/SOC 采样点')
    title.setStyleSheet('font-size:18px;font-weight:600;color:#213d57;padding:8px 0')
    layout.addWidget(title)
    note=QLabel(batch.spec['source']+'。片段按地图近邻站号选择，时钟以 SOC 跃升与换电完成对齐。'
                ' 按历史设施边界划分的换电结果可在「多日标定核查」查看。')
    note.setWordWrap(True);layout.addWidget(note)
    tabs=QTabWidget();layout.addWidget(tabs,1)
    dialog.views=tabs

    def page(name,description,headers,rows,clips=()):
        widget=QWidget();box=QVBoxLayout(widget)
        caption=QLabel(description);caption.setWordWrap(True);box.addWidget(caption)
        grid=panel.make_table(headers);panel.fill(grid,rows);box.addWidget(grid,1)
        tabs.addTab(widget,name)
        if clips:
            def inspect(row,_):
                dialog.close()
                if panel.clip_select.currentIndex()==clips[row]:panel.view_clip(clips[row])
                else:panel.clip_select.setCurrentIndex(clips[row])
            grid.cellDoubleClicked.connect(inspect)
        return grid

    roads=[(f'{r["key"][0]} · {r["key"][1].upper()}',
            f'{r["clip_count"]} / {r["vehicles"]} / {r["periods"]}',f'{r["actual"]:.1f}',
            f'{r["simulation"]:.1f}',f'{r["delta"]:+.1f}%',f'{r["agreement"]:.0%}',
            '优先复核' if r['review'] else '观察') for r in batch.roads]
    page('同向路段偏差',
         '同向路段在每个配对片段内两侧均累计至少 50 m。每组报告百米用时中位数及各片段相对偏差中位数，正值表示实车较慢。双击可打开代表片段。',
         ['路段／方向','片段／车／时段','实车 s/100 m','仿真 s/100 m','用时偏差','偏差同号比例','建议'],
         roads,[r['clip'] for r in batch.roads])

    def duration(entries):
        return f'{median(row[1] for row in entries):.0f}' if entries else '—'

    stops=[(key,len(a),duration(a),len(b),duration(b)) for key,(a,b) in batch.stops]
    page('实车停留与仿真候车',
         '实车为 GPS 识别的低速停留，仿真为归档等待事件。均取至少 30 s。距设施 65 m 内采用最近设施，其余按 50 m 网格归并。实车停留原因待核实。双击可打开片段。',
         ['停留位置','实车次数','实车中位 s','仿真次数','仿真中位 s'],stops,
         [(a or b)[0][0] for _,(a,b) in batch.stops])

    def soc(rows,column):
        return f'{median(row[column] for row in rows):.1f}%'

    swaps=[(key,len(rows),*(soc(rows,col) for col in range(1,5)),
            f'{min(r[2] for r in rows):.1f}%–{max(r[2] for r in rows):.1f}%') for key,rows in batch.swaps]
    page('换电前后 SOC',
         '按片段配对时使用的地图近邻站号汇总，显示前后 SOC 中位数。双击可打开片段，查看经核查的实车设施归属。',
         ['地图近邻站号','配对数','实车换前','实车换后','仿真换前','仿真换后','实车换后范围'],
         swaps,[rows[0][0] for _,rows in batch.swaps])

    flagged=[r for r in batch.roads if r['review']]
    advice=[('道路通行时间',
             '、'.join(f'{r["key"][0]} {r["key"][1].upper()}（{r["delta"]:+.1f}%）' for r in flagged)
             if flagged else '当前路段均未达到优先复核条件',
             '以车载工单区分空重载，补齐不同时段的通行样本，再核对方向速度。')]
    for key,rows in batch.swaps:
        advice.append(('换后 SOC 与周转输入',
                       f'{key} 附近片段中实车换后中位 {soc(rows,2)}，归档中位 {soc(rows,4)}',
                       '打开多日标定核查，按历史设施归属比较。'))
    common=[key for key,(a,b) in batch.stops if a and b and not key.startswith('未关联设施')]
    advice.append(('候车和服务时长','共同出现的设施：'+'、'.join(common[:4]) if common else '停留记录待与设施工单对照',
                   '先核对进场、叫号和作业起止时刻，再分开评价等待与服务时长。'))
    advice_table=page('标定复核线索',
         '优先复核条件为至少 3 个配对片段、2 辆实车、2 个时段、偏差中位数绝对值至少 20%，且至少三分之二偏差同号。当前样本用于筛查，软件沿用现有仿真参数。',
         ['待核对参数','当前观察','复核方式'],advice)
    advice_table.setWordWrap(True)
    advice_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
    for i in range(advice_table.rowCount()):advice_table.setRowHeight(i,64 if not i else 46)
    close=QPushButton('关闭');close.clicked.connect(dialog.close);layout.addWidget(close)
    return dialog
