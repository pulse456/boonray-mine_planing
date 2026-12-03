"""Reuse the Windows profile URI and Poppler settings from the traffic study."""
from pathlib import Path

HERE=Path(__file__).resolve().parent
common=HERE.parent/"research_traffic_tyre_followup_20261118"/"render_report.py"
script=common.read_text(encoding="utf8")
old="矿区交通组织与分轴轮胎费用分析报告.docx"
assert script.count(old)==1
script=script.replace(old,"窄路到达协调与返场保护配对分析报告.docx")
exec(compile(script,str(common),"exec"))
