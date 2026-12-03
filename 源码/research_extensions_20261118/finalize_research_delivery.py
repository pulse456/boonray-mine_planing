"""Validate completed research records and package only deliverable materials.

Does not launch simulations, change manuscripts or touch the production app.
"""
from pathlib import Path
import hashlib, json, zipfile, re
from lxml import etree
from pypdf import PdfReader

P = Path(__file__).resolve().parent
ROOT = P.parent
def read(name):
    return json.loads((P/name).read_text(encoding='utf8'))
def sha(file):
    h = hashlib.sha256()
    with Path(file).open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024), b''): h.update(chunk)
    return h.hexdigest()

summary = read('network_exploration_summary.json')
assert summary['completed'] == summary['planned'] == 30
assert not summary['missing'] and summary['external_audits_passed'] == 30
# The directory also holds engineering checks; identify the exact frozen 30 jobs.
plan=read('network_exploration_plan.json')
exact_audits=[]
for job in plan['jobs']:
    key=f'mixed_{job["mode"]}_{job["narrow_m"]:g}m_q{job["fraction"]:g}_n100_s{job["seed"]}_T1260.json'
    file=P/'network_archive_verification'/(key+'.audit.json')
    data=json.loads(file.read_text(encoding='utf8'))
    assert data['passed'] and not data['error_counts']
    assert 'station arrival SOC reconstructed from queue and removed pack' in data['checks_scope']
    assert 'physical vehicle travel overlap and path continuity' in data['checks_scope']
    exact_audits.append(file)

source_hashes=read('input_feasibility_audit.json')['source_sha256']
source_checks={name:sha(ROOT/name)==expected for name,expected in source_hashes.items()}
assert all(source_checks.values())
public_checks={}
for name in ['forward_download_audit.json','forward_download_marrviken_audit.json']:
    a=read(name)
    public_checks[Path(a['file']).name]=sha(a['file'])==a['sha256']
assert all(public_checks.values())
assert read('archive_verifier_negative_controls.json')['passed']==5
assert read('network_preflight_checks.json')['passed']==8
assert read('meso_traffic_prototype_checks.json')['n_pass']==11

docfile=P/'研究扩展综合分析报告_20261118.docx'
pdf=P/'report_render'/f'{docfile.stem}.pdf'
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','m':'http://schemas.openxmlformats.org/officeDocument/2006/math','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
with zipfile.ZipFile(docfile) as z:
    xml=etree.fromstring(z.read('word/document.xml'))
    bookmarks=set(xml.xpath('//w:bookmarkStart/@w:name',namespaces=ns))
    instructions=xml.xpath('//w:fldSimple/@w:instr',namespaces=ns)+xml.xpath('//w:instrText/text()',namespaces=ns)
    targets=[re.search(r'REF\s+(\w+)',i).group(1) for i in instructions if re.search(r'REF\s+(\w+)',i)]
    assert all(t in bookmarks for t in targets)
    anchors=xml.xpath('//w:hyperlink/@w:anchor',namespaces=ns)
    assert all(a in bookmarks for a in anchors)
    assert len(xml.xpath('//w:tbl',namespaces=ns))==4
    assert len(xml.xpath('//m:oMath',namespaces=ns))==2
    assert len(xml.xpath('//a:blip',namespaces=ns))==8
pages=PdfReader(pdf).pages
assert len(pages)==15
assert len(list((P/'report_render').glob('page-*.png')))==len(pages)
assert all(p.extract_text().strip() for p in pages)
rendertext='\n'.join(p.extract_text() for p in pages)
assert 'Error! Reference source not found' not in rendertext
qa={'docx':docfile.name,'pages':len(pages),'all_pages_visually_inspected':True,
    'tables':4,'embedded_figures':8,'editable_equations':2,'cross_reference_targets_valid':True,
    'superscript_citations_with_bookmark_links':True,
    'visual_checks':['No clipped text or overlapping elements','Three-line tables and bilingual captions','Title has no decorative border','Equations readable','All 15 pages inspected after final render'],
    'scope':'Visual and structural checks validate this report, not field validity of scenario parameters.'}
(P/'report_delivery_qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf8')

progress=read('research_progress.json')
progress.update({'stage':'completed_research_report_and_exploratory_evidence',
    'new_production_simulations':30,'baseline_reruns':0,'manuscript_or_software_edits':0,
    'traffic_engine_checks_passed':11,'integrated_preflight_checks_passed':8,
    'independent_archive_audits_passed':30,'archive_negative_controls_passed':5,
    'source_checks':source_checks,'new_runs_scope':'Isolated physical-scenario research with a fixed reference controller; not archived algorithm comparison',
    'pending':[],
    'future_requirements_before_field_or_final_software_use':['Confirm certified payload, axle and tyre limits, available traction power','Survey widths, passing points, intersection rules and material density','Confirm station-level charging power allocation','Obtain maintenance and weighing records for cost calibration','Review compatibility before any new strategy comparison'],
    'final_deliverables':[docfile.name,'图表与关键结果_20261118.zip'],
    'final_report_pages':15})
progress['completed'] += [x for x in ['isolated_integrated_network_30_runs','external_SOC_traffic_service_stock_return_replay','eight_report_figures_and_additional_diagnostics','final_report_15_pages_rendered_and_reviewed'] if x not in progress['completed']]
(P/'research_progress.json').write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf8')

readme='''# 工况聚类与载荷交通联动研究交付材料

主报告为《研究扩展综合分析报告_20261118.docx》，共15页，含8幅图、4张表及2组可编辑公式。

## 材料内容

- figures：报告图件及额外诊断图的PNG、SVG、PDF原件，可编辑矢量图与展示图分开保留。
- results：逐次指标、分组统计、道路聚类及公开数据分析摘要、费用表和情景参数。
- audit：30次运行的独立归档检查、负向校验摘要、源文件校验和、版本与范围说明。
- code：独立研究脚本及冻结实现快照，调用原项目地图与数据，不是生产软件安装包。

## 阅读顺序

先读报告第1节了解证据范围，第2—3节为道路分类，第4节为公开数据，第5节为人民币磨耗与风险假设，第6—7节为交通和整矿探索，第8节给出后续研究建议。

30次整矿运行采用3个探索种子和固定参考控制器，只用于比较新物理情景。不可把其数值与旧SS-AMBC、ALNS、GA或MCF归档混合排名。全部情景使用常态联合波动；未注入故障和SOC观测误差。维修费用是参数化敏感性，非企业实测成本。

新增载荷暂以87 t为质量上限，并考虑55 m³车厢体积：所设密度下煤炭有效上限49.5 t、剥离物87 t。厂家认证及车道/会车点现场调查仍是后续应用前提，不影响当前明确假设下的探索结果。

本包不含大型公开数据原件、企业原始GPS、第三方论文全文或模拟损坏的审计测试副本。原件及完整运行日志保留于项目research_extensions_20261118目录。早期不合格工程运行亦予保留，不纳入冻结v3的30次研究汇总。

正式软件、大论文及历史基线均未改动。
'''
(P/'交付说明_20261118.md').write_text(readme,encoding='utf8')

figure_names=['observed_road_clusters','joint_road_profiles','spatial_energy_atlas','forward_payload_diagnostics','wear_speed_payload_money_surface','payload_cost_sensitivity','network_payload_results','network_traffic_results','clustering_feasibility','traffic_exposure_diagnostic','traffic_single_corridor_sensitivity']
result_names=['network_exploration_metrics.csv','network_exploration_summary.json','network_exploration_plan.json','observed_road_clusters.csv','observed_road_clustering_report.json','observed_road_extraction_audit.json','cluster_transferability_checks.json','road_speed_grade_modeled_energy_profiles.csv','road_profile_sensitivity_report.json','forward_payload_findings.json','forward_bjorsjo_cycles.csv','forward_marrviken_cycles.csv','public_payload_statistics.json','payload_cost_scenario.json','payload_cost_sensitivity.csv','payload_cost_sensitivity_report.json','payload_cost_physical_price_factorial.csv','payload_failure_risk_report.json','payload_failure_risk_scenario.json','payload_failure_risk_sensitivity.csv','wear_speed_payload_money_parameters.json','wear_speed_payload_money_table.csv','traffic_single_corridor_sensitivity.csv','traffic_single_corridor_sensitivity.json','spatial_energy_atlas_audit.json']
audit_names=['network_compatibility_review.json','network_preflight_checks.json','meso_traffic_prototype_checks.json','archive_verifier_negative_controls.json','report_delivery_qa.json','forward_download_audit.json','forward_download_marrviken_audit.json','input_feasibility_audit.json','software_context_review.json','research_progress.json']
entries={P/'交付说明_20261118.md':'README.md',docfile:docfile.name}
for stem in figure_names:
    for ext in ['png','svg','pdf']:
        f=P/f'{stem}.{ext}'
        if f.exists():entries[f]='figures/'+f.name
for n in result_names:entries[P/n]='results/'+n
for n in audit_names:entries[P/n]='audit/'+n
for f in exact_audits:entries[f]='audit/independent_runs/'+f.name
for f in P.glob('*.py'):entries[f]='code/'+f.name
for folder in ['network_code_versions','network_model_manifests']:
    for f in (P/folder).rglob('*'):
        if f.is_file() and '__pycache__' not in f.parts:entries[f]='code/'+str(f.relative_to(P)).replace('\\','/')
manifest={'scope':'Completed exploratory research; no final app or thesis edits',
    'study_runs':30,'independent_audits_passed':30,'source_checks':source_checks,'public_checksum_checks':public_checks,
    'limitations':['3 exploration seeds, not formal independent confirmation','Scenario maintenance costs and terrain/traffic parameters','No archived strategy ranking'],
    'files':[{'path':dest,'bytes':f.stat().st_size,'sha256':sha(f)} for f,dest in sorted(entries.items(),key=lambda z:z[1])]}
(P/'final_delivery_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
with zipfile.ZipFile(P/'图表与关键结果_20261118.zip','w',zipfile.ZIP_DEFLATED) as z:
    for f,dest in sorted(entries.items(),key=lambda z:z[1]):z.write(f,dest)
    z.write(P/'final_delivery_manifest.json','manifest.json')
with zipfile.ZipFile(P/'图表与关键结果_20261118.zip') as z:assert z.testzip() is None
print(json.dumps({'report_pages':len(pages),'study_runs':30,'independent_audits':30,'source_checks':source_checks,'public_checksums':public_checks,'package_files':len(entries)+1,'zip_bytes':(P/'图表与关键结果_20261118.zip').stat().st_size},ensure_ascii=False,indent=2))
