"""Render the Word report with the packaged Windows workflow."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
common = HERE.parent/"research_traffic_tyre_followup_20261118"/"render_report.py"
source = common.read_text(encoding="utf8")
source = source.replace("矿区交通组织与分轴轮胎费用分析报告.docx","立即清空MCF与逐车前瞻调度配对分析报告.docx")
source = source.replace("report_render","report_render_final")
exec(compile(source,str(common),"exec"))
