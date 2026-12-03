"""Invoke the managed Windows document renderer with native Poppler."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
common = HERE.parent/"research_traffic_tyre_followup_20261118"/"render_report.py"
source = common.read_text(encoding="utf8")
original = "矿区交通组织与分轴轮胎费用分析报告.docx"
assert source.count(original) == 1
source = source.replace(original, "矿区分批发车与班末返场优化配对分析报告.docx")
exec(compile(source, str(common), "exec"))
