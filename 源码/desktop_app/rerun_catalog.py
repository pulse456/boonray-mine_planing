"""Read-only matrix and replay adapters for the completed workbench rerun."""
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from statistics import mean
import csv

from core import ASSETS, data_root, evaluate, read, sha
from locations import PROJECTS_HOME, SOFTWARE_HOME
from operations import RESOURCE_KEYS
from resource_decision import actual_facilities
from traffic_runtime import MODEL as TRAFFIC_MODEL, ROOT as TRAFFIC_ROOT, VERSION

ARCHIVE = SOFTWARE_HOME/'运营实验重跑_20261202'
MAIN_PROJECT = PROJECTS_HOME/'煤剥混合_工作台实验重跑_20261202'
EXAMPLE_PROJECT = PROJECTS_HOME/'煤剥混合_铲位样例重跑_20261202'
GROUPS = {
    'main':'百车铲位与换电', 'resource':'资源扩容', 'recovery/fault':'设施停运',
    'recovery/normal':'无故障对照', 'traffic/paired/ordinary':'普通道路配对',
    'traffic/paired/narrow':'窄路配对', 'traffic/stress/narrow':'窄路压力测试',
    'traffic/validation/ordinary':'到铲预测验证', 'local_traffic':'项目交通算例',
    'engineering':'16 车铲位工程样例',
}
BOOKING = ('total_tons','coal_tons','spoil_tons')


def inside(root, relative):
    value=Path(relative)
    target=(root/value).resolve()
    if value.is_absolute() or not target.is_relative_to(root.resolve()):
        raise ValueError('归档文件引用超出数据目录')
    return target


def archived_replay_path(value):
    parts=Path(value).parts
    for marker in ('运营实验重跑_20261202','项目数据'):
        if marker in parts:
            return inside(SOFTWARE_HOME,Path(*parts[parts.index(marker):]))
    raise ValueError('回放索引不属于工作台归档')


def number(row, key):
    val=row.get(key)
    return float(val) if val not in (None,'') else None


@dataclass(frozen=True)
class RerunReplay:
    file: Path
    mine: Path
    mine_digest: str
    result: dict
    study_map_digest: str | None = None

    def verify(self):
        if sha(self.file)!=self.result['replay_sha256'] or sha(self.mine)!=self.mine_digest:
            raise ValueError('本班次回放或对应矿场版本校验失败')


class RerunCatalog:
    def __init__(self, root=ARCHIVE):
        self.root=root
        self.report=read(root/'完整重跑汇总.json')
        if self.report['missing'] or self.report['planned']!=self.report['completed']:
            raise ValueError('重跑批次尚未完成归档')
        self.targets=self.report['campaign']['targets']
        self.costs=self.report['campaign']['costs']
        with (root/'完整重跑逐班.csv').open(encoding='utf-8-sig',newline='') as handle:
            rows=list(csv.DictReader(handle))
        self.rows={row['id']:row for row in rows}
        if len(rows)!=len(self.rows) or len(rows)!=self.report['completed']:
            raise ValueError('重跑逐班表与汇总记录数量不一致')
        self.add_engineering_examples()

    @cached_property
    def model_hashes(self):
        manifest=read(ASSETS/'manifest.json')
        return {row['relative']:row['snapshot_sha256'] for row in manifest['files']}

    def add_engineering_examples(self):
        path=self.root/'16车铲位样例复算.json'
        if not path.is_file():return
        for sample in read(path)['runs']:
            r=read(inside(EXAMPLE_PROJECT,'runs/'+sample['run_id']+'/result.json'))
            k=r['kpi'];s=sample['scenario']
            fee=evaluate(r,self.costs,self.targets)
            self.rows[sample['run_id']]=dict(
                id=sample['run_id'],family='engineering',
                condition='移动铲位' if s.get('shovel_mobility_m_per_day') else '固定铲位',
                method='SS-AMBC',resources='/'.join(str(s[key]) for key in RESOURCE_KEYS),
                seed=s['seed'],shift_min=s['shift_min'],scope='工程样例',audit=str(sample['audit']),
                replay=sample['replay'],replay_sha256=sample['replay_sha256'],
                total_cost=fee['total'],unit_cost=fee['unit_cost'],
                **{name:k[name] for name in BOOKING},
                **{f'fee_{key}':value for key,value in fee['components'].items()},
            )

    @staticmethod
    def group(row):
        family=row['family']
        return family+'/'+row['condition'] if family in ('traffic','recovery') else family

    def cells(self, group, case):
        grouped=defaultdict(list)
        for row in self.rows.values():
            if self.group(row)!=group or (group=='resource' and row['condition']!=case):
                continue
            resources=tuple(int(x) for x in row['resources'].split('/')) if group!='local_traffic' else (
                f'{row["resources"]} · {row["condition"]} · {row["seed"]} · {row["id"][-5:]}',)
            label=row['condition'] if group in ('main','engineering') else row['method']
            grouped[resources,label].append(row)
        cells=[]
        for (resources,label),rows in grouped.items():
            entries=sorted((self.entry(row) for row in rows),key=lambda row:row['seed'])
            total=sum(e['tonnes'] for e in entries)
            priced=all(e['amount'] is not None for e in entries)
            total_fee=sum(e['amount'] for e in entries) if priced else None
            first=rows[0]
            shift=float(first['shift_min'])
            comparable=first['scope']=='煤剥混合21小时'
            cells.append(dict(configuration=resources,label=label,method=first['method'],case=case,
                context=f'{shift:g} min · {first["scope"]}',entries=entries,tonnes=mean(e['tonnes'] for e in entries),
                cost=total_fee/total if total_fee is not None and total else None,
                counts=[sum(e['audit'] for e in entries),len(entries)],coverage=len(entries),
                target_scope=comparable,cost_ready=priced and comparable,
                load_profile='DN145 · 87 t/趟' if group in ('main','resource','engineering') else ''))
        return cells

    @staticmethod
    def entry(row):
        return dict(seed=int(row['seed']),tonnes=float(row['total_tons']),coal=float(row['coal_tons']),
                    spoil=float(row['spoil_tons']),audit=row['audit']=='True',amount=number(row,'total_cost'),
                    cost=number(row,'unit_cost'),arrival_soc=number(row,'minimum_swap_soc'),
                    run_id=row['id'],digest=row['replay_sha256'],shift_min=float(row['shift_min']),
                    components={k[4:]:float(v) for k,v in row.items() if k.startswith('fee_') and v not in ('',None)},
                    diagnostics={k:number(row,v) for k,v in
                                 [('loading_wait','load_wait'),('swap_wait','swap_wait'),
                                  ('waiting','total_wait'),('returned','return_count')]})

    def find(self, entry):
        row=self.rows.get(entry.get('run_id'))
        if not row or row['replay_sha256']!=entry['digest'] or float(row['total_tons'])!=entry['tonnes']:
            return None
        if not archived_replay_path(row['replay']).is_file():return None
        return row

    def replay(self, row, label):
        identity=row['id']
        family=row['family']
        if family in ('main','engineering'):
            project=MAIN_PROJECT if family=='main' else EXAMPLE_PROJECT
            saved=read(inside(project,f'runs/{identity}/result.json'))
            file=inside(project,saved['replay_file'])
        else:
            folder=inside(self.root,f'runs/{identity}')
            saved=read(folder/'result.json')
            if saved['run_spec']['id']!=identity or saved['rerun_replay_sha256']!=row['replay_sha256']:
                raise ValueError('所选班次与重跑归档不一致')
            file=inside(folder,saved['rerun_replay'])
        if file != archived_replay_path(row['replay']):
            raise ValueError('所选班次的回放路径与发布清单不一致')
        revision=0
        study_digest=None
        if family in ('main','engineering','local_traffic'):
            if family=='local_traffic':
                project=inside(MAIN_PROJECT,'交通算例快照/'+identity)
            revision=saved.get('mine_revision',0)
            model='models' if revision==0 else read(project/'project.json')['mine_revisions'][str(revision)]['directory']
            mine=inside(project,model+'/mine.json')
            mine_digest=saved['mine_model_sha256']
        elif family=='traffic':
            mine=TRAFFIC_MODEL/'mine.json'
            mine_digest=read(TRAFFIC_ROOT/'manifest.json')[mine.relative_to(TRAFFIC_ROOT).as_posix()]
            study_digest=mine_digest
        else:
            mine=data_root(saved.get('case','mixed'))/'model/mine.json'
            mine_digest=self.model_hashes[mine.relative_to(ASSETS).as_posix()]
        if family=='traffic':
            parameters={**saved['run_spec']['config'],'seed':saved['run_spec']['seed']}
        else:
            parameters=saved['parameters']
        if int(row['seed'])!=parameters['seed'] or saved['kpi']['total_tons']!=float(row['total_tons']):
            raise ValueError('所选班次的种子或运量与发布记录不一致')
        result={**saved,'engine':VERSION if family in ('traffic','local_traffic') else None,
                'parameters':parameters,'case':saved.get('case','mixed'),'run_id':identity,
                'display_method':label,'mine_revision':revision,'study_source':'工作台重跑归档',
                'audit':{**saved['audit'],'passed':row['audit']=='True'},'replay_sha256':row['replay_sha256']}
        return RerunReplay(file,mine,mine_digest,result,study_digest)
