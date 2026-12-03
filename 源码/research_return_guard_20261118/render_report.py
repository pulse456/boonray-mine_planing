"""Use the verified Windows renderer setup from the traffic study."""
from pathlib import Path

P=Path(__file__).resolve().parent
template=P.parent/"research_traffic_tyre_followup_20261118"/"render_report.py"
source=template.read_text(encoding="utf8")
assert source.count("矿区交通组织与分轴轮胎费用分析报告.docx")==1
source=source.replace("矿区交通组织与分轴轮胎费用分析报告.docx","矿区返场保护与分物料运量配对分析报告.docx")
exec(compile(source,str(template),"exec"))
