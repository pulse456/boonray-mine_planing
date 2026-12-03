"""Bundle published research summaries for the desktop archive browser."""
import csv
import json
import shutil
from pathlib import Path

from core import sha, write

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / 'desktop_app/assets/study_archive'
CYCLE = 'research_dispatch_cycle_20261119'
FLOW = 'research_narrow_flow_20261119'
GUARD = 'research_return_guard_20261118'
TRAFFIC = 'research_traffic_tyre_followup_20261118'
EXTENSIONS = 'research_extensions_20261118'


def build():
    DEST.mkdir(parents=True, exist_ok=True)
    sources = {}

    def load(folder, name):
        path = ROOT / folder / name
        sources[f'{folder}/{name}'] = sha(path)
        if path.suffix == '.csv':
            with path.open(encoding='utf-8-sig', newline='') as handle:
                return list(csv.DictReader(handle))
        return json.loads(path.read_text(encoding='utf-8-sig'))

    plan = load(CYCLE, 'plan.json')
    cycles = load(CYCLE, 'results.json')
    seeds = sorted({seed for _, seed in plan['jobs']})
    for group in cycles.values():
        assert sorted(row['seed'] for row in group['rows']) == seeds
        assert sum(row['audit_passed'] for row in group['rows']) == group['audit_passed']
    for stage in ('dispatch', 'full'):
        for row in cycles[stage]['rows']:
            suffix = f'{stage}_{row["seed"]}'
            audit = load(CYCLE, f'replay/{suffix}.json')
            assert audit['passed'] == row['audit_passed']
            archived_run = ROOT / CYCLE / 'runs' / f'{suffix}.json.gz'
            sources[str(archived_run.relative_to(ROOT)).replace('\\', '/')] = sha(archived_run)

    cluster = load(EXTENSIONS, 'observed_road_clustering_report.json')
    coverage = load(EXTENSIONS, 'cluster_transferability_checks.json')
    roads = load(EXTENSIONS, 'observed_road_clusters.csv')
    assert len(roads) == cluster['retained_block_direction_load_rows']
    map_file = ROOT / 'mine_map_v2_20261019/model/mine.json'
    assert sha(map_file) == plan['map_sha256']['mine.json']
    sources[map_file.relative_to(ROOT).as_posix()] = sha(map_file)
    mine = json.loads(map_file.read_text(encoding='utf8'))

    payload = load(EXTENSIONS, 'network_exploration_summary.json')
    tyres = load(TRAFFIC, 'summary.json')
    reports = {}
    for key, folder, name in (
        ('cycle', CYCLE, '矿区分批发车与班末返场优化配对分析报告.docx'),
        ('flow', FLOW, '窄路到达协调与返场保护配对分析报告.docx'),
        ('guard', GUARD, '矿区返场保护与分物料运量配对分析报告.docx'),
        ('traffic', TRAFFIC, '矿区交通组织与分轴轮胎费用分析报告.docx'),
        ('extensions', EXTENSIONS, '研究扩展综合分析报告_20261118.docx'),
    ):
        path = ROOT / folder / name
        shutil.copy2(path, DEST / name)
        sources[f'{folder}/{name}'] = sha(path)
        reports[key] = name
    write(DEST / 'archive.json', {
        'schema': 'mine-study-archive.v1', 'date': '2026-11-19',
        'plan': plan, 'cycles': cycles, 'findings': load(CYCLE, 'findings.json'),
        'traffic': load(TRAFFIC, 'paired_metrics.csv'),
        'flow': load(FLOW, 'metrics.csv'), 'guard': load(GUARD, 'paired_metrics.csv'),
        'cluster': cluster, 'coverage': coverage, 'roads': roads,
        'map_lines': [road['points_m'] for road in mine['roads']],
        'map_origin': mine['metadata']['origin_lonlat'],
        'map_radius': mine['metadata']['earth_radius_m'],
        'payload': payload, 'payload_runs': load(EXTENSIONS, 'network_exploration_metrics.csv'),
        'tyre_summary': tyres['old_tyre_ordinary'],
        'tyre_assumptions': load(TRAFFIC, 'tyre_assumptions.json'),
        'tyres': load(TRAFFIC, 'tyre_costs.csv'),
        'external_payload': load(EXTENSIONS, 'forward_payload_findings.json'),
        'reports': reports, 'sources': sources,
    })


if __name__ == '__main__':
    build()
