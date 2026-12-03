"""Project persistence and evaluation independent of Qt and the research kernel."""
from pathlib import Path
from datetime import datetime
import csv
import hashlib
import json
import math
import os
import sys
import time
import uuid
from locations import PROJECTS_HOME

BASE = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
ASSETS = BASE/'assets'
DEFAULT_PROJECTS = PROJECTS_HOME
CASE_NAMES = {'mixed': '煤剥混合', 'spoil': '全剥离'}
METRICS = [('total_tons','总运输量 t'), ('coal_tons','采煤量 t'), ('spoil_tons','剥离量 t'),
    ('completed_trips','完成趟次'), ('swap_count','换电次数'), ('swap_arrival_soc_min_pct','最低到站SOC %'),
    ('swap_arrival_soc_mean_pct','平均到站SOC %'), ('empty_distance_km','空驶距离 km'),
    ('load_queue_min','装载等待 车·min'), ('dump_queue_min','卸载等待 车·min'),
    ('swap_queue_min','换电等待 车·min'), ('dispatch_hold_min','调度滞留 车·min'),
    ('avg_shovel_utilization_pct','电铲平均利用率 %'), ('equivalent_energy_kwh_assumed','容量换算电量 kWh'),
    ('unreturned_trucks','未返场车辆')]


def read(path):
    for attempt in range(40):
        try:return json.loads(Path(path).read_text(encoding='utf-8-sig'))
        except PermissionError:
            if attempt==39:raise
            time.sleep(.025)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.'+uuid.uuid4().hex+'.writing')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')
    # Windows readers and virus scanners can hold a brief non-delete-shared handle.
    # Retain atomic replacement and retry, rather than exposing partial JSON.
    for attempt in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt==39:raise
            time.sleep(.025)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def process_identity(pid):
    """Windows process creation token prevents PID reuse from looking like a live job."""
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=kernel.OpenProcess(0x1000,False,int(pid))
    if not handle:return None
    try:
        values=[wintypes.FILETIME() for _ in range(4)]
        if kernel.GetProcessTimes(handle,*[ctypes.byref(v) for v in values]):
            return str((values[0].dwHighDateTime<<32)|values[0].dwLowDateTime)
    finally:kernel.CloseHandle(handle)
    return None


def data_root(case):
    if case not in CASE_NAMES:
        raise ValueError('不支持的工况')
    return ASSETS/'research/mine_operations_v12_joint_20261021'/case


def validate_scenario(s):
    limits = {'truck_count': (1,1000), 'shovel_count': (1,100), 'station_count': (1,50),
              'battery_packs_per_station': (1,20), 'shift_min': (30,4320), 'seed': (0,2147483647)}
    for k,(low,high) in limits.items():
        value=s.get(k)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:
            raise ValueError(f'{k}应为{low}—{high}之间的有限数值')
        if k!='shift_min' and int(value)!=value:
            raise ValueError(f'{k}必须是整数')
    return dict(s)


class Project:
    def __init__(self, file, recover=True):
        self.file=Path(file).resolve(); self.root=self.file.parent; self.meta=read(self.file)
        if self.root.drive.upper()!='D:': raise ValueError('本版项目数据请保存在D盘')
        if self.meta.get('schema')!='mine-desktop-project.v1': raise ValueError('项目格式不受支持')
        if self.meta.get('case') not in CASE_NAMES: raise ValueError('项目工况不受支持')
        if self.meta['bundle_id']!=read(ASSETS/'manifest.json')['bundle_id']:
            raise ValueError('项目计算版本与本软件不一致，请使用对应版本打开')
        for rel,digest in self.meta['model_files'].items():
            if sha(self.path(rel))!=digest: raise ValueError('项目模型发生未发布修改：'+rel)
        for version in self.meta.get('mine_revisions',{}).values():
            for rel,digest in version['files'].items():
                if sha(self.path(rel))!=digest:raise ValueError('已发布矿场版本文件发生修改：'+rel)
        validate_scenario(self.meta['scenario'])
        for path in sorted((self.root/'jobs').glob('*.json')) if recover else []:
            job=read(path)
            if job.get('state') in {'running','queued','cancelling'}:
                if job.get('worker_pid') and job.get('process_identity') and process_identity(job['worker_pid'])==job['process_identity']:
                    raise ValueError(f'该项目的计算进程仍在运行（PID {job["worker_pid"]}），请等待结束后再打开')
                job.update(state='interrupted',message='上次程序退出前未完成，结果未计入完成运行')
                write(path,job)

    @classmethod
    def create(cls, parent, name, case='mixed'):
        name=name.strip()
        if not name or name in {'.','..'} or any(c in name for c in '\\/:*?"<>|'):
            raise ValueError('项目名称包含非法字符')
        root=Path(parent).resolve()/name
        if root.drive.upper()!='D:':raise ValueError('请选择D盘项目目录')
        if root.exists() and any(root.iterdir()):raise ValueError('目标目录非空，请选择新的项目名称')
        root.mkdir(parents=True,exist_ok=True)
        import shutil
        files={}
        for name in ['mine.json','query_joint_shrinkage_100.json']:
            dest=root/'models'/name;dest.parent.mkdir(exist_ok=True)
            shutil.copy2(data_root(case)/'model'/name,dest);files[dest.relative_to(root).as_posix()]=sha(dest)
        for folder in ['jobs','runs','evaluations','reports','cache']: (root/folder).mkdir(exist_ok=True)
        meta={'schema':'mine-desktop-project.v1','id':uuid.uuid4().hex,'name':root.name,'created':stamp(),
              'case':case,'bundle_id':read(ASSETS/'manifest.json')['bundle_id'],'model_files':files,
              'scenario':{'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5,
                          'shift_min':1260.,'seed':20885001},'costs':{},'last_result':None}
        # Current user-corrected models are published as r0001, leaving the
        # frozen r0000 intact. The worker then explicitly loads the new revision.
        from locations import SOFTWARE_HOME
        template=SOFTWARE_HOME/'当前矿场模板'/case
        if (template/'template.json').exists():
            declaration=read(template/'template.json');version_files={}
            for filename,digest in declaration['files'].items():
                source=template/filename
                if sha(source)!=digest:raise ValueError('当前矿场模板校验失败：'+filename)
                dest=root/'models/revisions/r0001'/filename;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest);version_files[dest.relative_to(root).as_posix()]=digest
            meta.update(current_revision=1,mine_revisions={'0':{'directory':'models','files':dict(files),'note':'原始冻结模板','created':meta['created']},
                '1':{'directory':'models/revisions/r0001','files':version_files,'note':declaration['note'],'created':meta['created'],'parent_revision':0}})
        write(root/'project.json',meta)
        return cls(root/'project.json')

    def save(self):
        validate_scenario(self.meta['scenario']);self.meta['saved']=stamp();write(self.file,self.meta)

    @property
    def current_revision(self):return int(self.meta.get('current_revision',0))

    def path(self,relative):
        value=Path(relative)
        resolved=(self.root/value).resolve()
        if value.is_absolute() or not resolved.is_relative_to(self.root):raise ValueError('项目引用路径超出项目目录：'+str(relative))
        return resolved

    def model_dir(self,revision=None):
        revision=self.current_revision if revision is None else int(revision)
        if revision==0:return self.root/'models'
        entry=self.meta.get('mine_revisions',{}).get(str(revision))
        if entry is None:raise ValueError('矿场版本不存在：'+str(revision))
        return self.path(entry['directory'])

    def select_revision(self,revision):
        self.model_dir(revision);self.meta['current_revision']=int(revision);self.save()

    def new_job(self,kind, payload):
        identity=uuid.uuid4().hex
        payload=dict(payload);payload.setdefault('mine_revision',self.current_revision)
        j={'id':identity,'kind':kind,'state':'queued','created':stamp(),'project':str(self.file),'payload':payload}
        write(self.root/'jobs'/f'{identity}.json',j);return j

    def results(self):
        return [read(p) for p in sorted((self.root/'runs').glob('*/result.json'),key=lambda p:p.stat().st_mtime,reverse=True)]


def evaluate(result, params, targets=None):
    k=result['kpi'];p=result['parameters'];components={};omitted=[]
    units={'energy_price_per_kwh':k['equivalent_energy_kwh_assumed'],
           'vehicle_fee_per_hour':p['truck_count']*p['shift_min']/60,
           'shovel_fee_per_hour':p['shovel_count']*p['shift_min']/60,
           'station_fee_per_hour':p['station_count']*p['shift_min']/60,
           'turnover_slot_fee_per_hour':p['station_count']*p['battery_packs_per_station']*p['shift_min']/60,
           'swap_service_fee_per_event':k['swap_count'],
           'maintenance_fee_per_km':sum(k['distance_km_by_type'].values())}
    for key,count in units.items():
        value=params.get(key)
        if key=='energy_price_per_kwh' and params.get('swap_fee_includes_energy'):
            omitted.append('电费已包含在换电服务费中');continue
        if value in (None,''):omitted.append(key);continue
        if isinstance(value,bool) or not math.isfinite(float(value)) or float(value)<0: raise ValueError('费率必须是非负有限数：'+key)
        components[key]=float(value)*count
    total=sum(components.values()) if components else None
    target_status={key:k[key]>=float(value) for key,value in (targets or {}).items() if value is not None}
    from operations import cost_coverage
    missing_costs=cost_coverage(params)
    return {'id':uuid.uuid4().hex,'created':stamp(),'run_id':result['run_id'],'result_sha256':result['result_identity'],
            'parameters':params,'components':components,'omitted':omitted,'total':total,
            'unit_cost':total/k['total_tons'] if total is not None and k['total_tons']>0 else None,
            'targets':targets or {},'target_met':target_status,'simulation_rerun':False,
            'eligible':bool(result['audit']['passed'] and all(target_status.values()) and total is not None and not missing_costs),
            'missing_costs':missing_costs,
            'basis':'所填费率下的已计费用，电量为800 kWh名义容量换算，非实测全成本'}


def export_files(project, result, valuation, destination, *, tyres=None):
    """Export frozen data consistently; PDF rendering is done by native Qt."""
    import html
    folder=Path(destination);folder.mkdir(parents=True,exist_ok=True)
    research=result.get('engine')=='traffic-research.v1'
    basename=('Traffic-V5_' if research else 'SS-AMBC_')+result['run_id'][:12]
    metrics=METRICS+[('traffic_wait_truck_min','道路通行等待 车·min'),
                     ('passing_slowdown_truck_min','会车限速增加的行驶时间 车·min'),
                     ('returned','已返场车辆')] if research else METRICS
    rows=[(label,result['kpi'].get(key)) for key,label in metrics if not research or key in result['kpi']]
    with (folder/(basename+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['指标','数值']);writer.writerows(rows)
    export={'project':project.meta,'result':result,'evaluation':valuation}
    if tyres:export['tyre_evaluation']=tyres
    write(folder/(basename+'.json'),export)
    def fmt(v):return '—' if v is None else f'{v:,.3f}'.rstrip('0').rstrip('.') if isinstance(v,(int,float)) else str(v)
    def html_table(values):
        return '<table width="100%">'+''.join('<tr><th width="48%">'+html.escape(str(a))+'</th><td>'+html.escape(fmt(b))+'</td></tr>' for a,b in values)+'</table>'
    evaluation_html='<p>尚未提供费用，不作经济推荐。</p>'
    if valuation:
        cost_names={'energy_price_per_kwh':'电费','vehicle_fee_per_hour':'车辆费','shovel_fee_per_hour':'电铲费','station_fee_per_hour':'站点费',
            'turnover_slot_fee_per_hour':'电池周转名额费','swap_service_fee_per_event':'换电服务费','maintenance_fee_per_km':'维护费'}
        evaluation_html=html_table([(cost_names.get(k,k),v) for k,v in valuation['components'].items()]+[('已计费用合计',valuation['total']),('已计单位费用 / t',valuation['unit_cost'])])
        evaluation_html+=f"<p>{html.escape(valuation['basis'])}</p><p>未计入项目：{html.escape('、'.join(cost_names.get(k,k) for k in valuation['omitted']))}</p>"
    page='''<!doctype html><html><head><meta charset="utf-8"><style>body{font-family:"Microsoft YaHei";color:#202f3c;font-size:11pt}h1{font-size:20pt}h2{font-size:14pt}table{border-collapse:collapse;width:100%}td,th{padding:7px;border:1px solid #d4dce5;text-align:left}th{background:#eef2f6}pre{white-space:pre-wrap;font-size:9pt}</style></head><body>'''
    scope={'mixed':'煤剥混合','spoil':'全剥离','coal':'采煤'}.get(result.get('material_scope',project.meta['case']),project.meta['case'])
    page+=f'<h1>矿用电动载运装备运营方案分析报告</h1><p>项目：{html.escape(project.meta["name"])}　工况：{scope}　方法：{html.escape(result.get("display_method","最终SS-AMBC"))}</p>'
    page+=f'<p>运行：{result["run_id"]}　生成时间：{stamp()}<br>独立回放审计：{"通过" if result["audit"]["passed"] else "未通过"}</p>'
    page+='<h2>运营结果</h2>'+html_table(rows)+'<h2>条件性费用评价</h2>'+evaluation_html
    if tyres:
        costs=tyres['cost']
        page+='<h2>分轴轮胎磨耗情景</h2>'+html_table([('前轴',costs['front']),('后轴',costs['rear']),
                ('磨耗费用合计',costs['total']),('每吨磨耗费用',costs['per_ton'])])
        page+='<p>按已执行路段估算，单列于上述运营费用。参数与回放摘要见同名 JSON。</p>'
    p=result['parameters']
    page+='<h2>运行条件与追溯</h2>'+html_table([('矿车数量',p['truck_count']),('电铲数量',p['shovel_count']),
        ('换电站数量',p['station_count']),('每站周转名额',p['battery_packs_per_station']),('班次时长 min',p['shift_min']),
        ('环境随机种子',str(p['seed'])),('车辆名义容量 kWh',800),('常态联合波动版本',result.get('uncertainty',{}).get('contract','joint-routine.v1') if research else 'joint-routine.v1'),
        ('最终分工况配置',result['selected_candidate']),('矿场版本',f'r{result.get("mine_revision",0):04d}'),('独立回放违规数',result['audit']['violation_count'])])
    model_digest=result.get('traffic_manifest_sha256',result['bundle_id'])
    page+='<p>模型版本摘要：'+model_digest[:20]+'<br>运行身份摘要：'+result['result_identity'][:20]+'</p>'
    page+='<p>运行采用常态联合波动与现有安全约束。当前SOC无附加观测误差，充电无随机误差。工况参数包含历史迁移估计，不代表新增道路完成实测验证。本报告不构成现场车辆控制指令。</p></body></html>'
    (folder/(basename+'.html')).write_text(page,encoding='utf8')
    return page,folder/basename
