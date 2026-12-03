"""Standard task intake. Import never publishes routing coefficients implicitly."""
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
import csv,math,uuid
from core import write,sha,stamp

FIELDS=['task_id','vehicle_id','start_time','end_time','from_id','to_id','payload_state','distance_km','soc_start_pct','soc_end_pct']

def export_template(destination):
    file=Path(destination)
    with file.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(FIELDS)
        w.writerow(['EXAMPLE-001','TRUCK-001','2026-11-16T08:00:00+08:00','2026-11-16T08:30:00+08:00','FAC_001','FAC_020','loaded',5.0,80,65])
    file.with_suffix('.说明.txt').write_text('模板中的一行是合成教学示例，导入真实数据前请删除。时间含时区；距离km；SOC为0—100；载荷仅empty/loaded。净SOC回升保留并标记，不直接视为再生制动。任务统计不等于切片标定，不自动覆盖模型。',encoding='utf8')
    return file

def import_tasks(project,file):
    file=Path(file);records=[];excluded=[];seen=set();groups=defaultdict(list);warnings=Counter()
    with file.open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);missing=set(FIELDS)-set(reader.fieldnames or [])
        if missing:raise ValueError('CSV缺少列：'+', '.join(sorted(missing))+'。请下载标准模板并统一字段。')
        for line,row in enumerate(reader,2):
            try:
                row={k:(row[k] or '').strip() for k in FIELDS}
                if not all(row[k] for k in ['task_id','vehicle_id','from_id','to_id']):raise ValueError('任务、车辆、起点和终点编号不能为空')
                if row['task_id'] in seen:raise ValueError('重复任务编号')
                started=datetime.fromisoformat(row['start_time']);ended=datetime.fromisoformat(row['end_time'])
                if started.tzinfo is None or ended.tzinfo is None:raise ValueError('时间需要时区，例如+08:00')
                minutes=(ended-started).total_seconds()/60
                if minutes<=0:raise ValueError('结束时间必须晚于开始时间')
                for k in ['distance_km','soc_start_pct','soc_end_pct']:
                    row[k]=float(row[k])
                    if not math.isfinite(row[k]):raise ValueError(k+'不是有限数')
                if row['distance_km']<=0:raise ValueError('行驶距离必须大于0 km')
                if not 0<=row['soc_start_pct']<=100 or not 0<=row['soc_end_pct']<=100:raise ValueError('SOC须在0—100之间')
                if row['payload_state'] not in {'empty','loaded'}:raise ValueError('载荷状态仅接受empty或loaded')
                row['duration_min']=minutes;row['net_soc_delta_pct']=row['soc_start_pct']-row['soc_end_pct'];row['quality_flags']=[]
                for condition,flag in [(row['net_soc_delta_pct']<0,'NET_SOC_RISE'),(row['distance_km']<.5,'SHORT_INTERVAL'),(row['net_soc_delta_pct']==0,'ZERO_SOC_CHANGE')]:
                    if condition:row['quality_flags'].append(flag);warnings[flag]+=1
                seen.add(row['task_id']);records.append(row);groups[(row['from_id'],row['to_id'],row['payload_state'])].append(row)
            except (ValueError,TypeError) as e:excluded.append(dict(line=line,task_id=row.get('task_id',''),reason=str(e)))
    if not records:raise ValueError('没有可用任务。'+('; '.join(r['reason'] for r in excluded[:3]) or '文件为空'))
    summaries=[]
    for (a,b,payload),items in groups.items():
        distance=sum(r['distance_km'] for r in items)
        summaries.append(dict(from_id=a,to_id=b,payload_state=payload,n=len(items),distance_km=distance,
                              net_soc_pct_per_km=sum(r['net_soc_delta_pct'] for r in items)/distance,
                              travel_min_per_km=sum(r['duration_min'] for r in items)/distance,
                              source='imported_task_summary_not_slice_calibration'))
    identity=uuid.uuid4().hex;folder=project.root/'datasets'/identity
    result=dict(schema='task-intake.v1',id=identity,created=stamp(),source_name=file.name,source_sha256=sha(file),
                accepted=len(records),excluded_count=len(excluded),vehicle_count=len({r['vehicle_id'] for r in records}),
                quality_counts=dict(warnings),groups=summaries,excluded=excluded,model_published=False,
                scope='仅任务尺度描述统计；未进行轨迹匹配、切片标定或独立精度验证')
    write(folder/'quality_report.json',result)
    with (folder/'standard_tasks.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=FIELDS+['duration_min','net_soc_delta_pct','quality_flags'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for row in records:w.writerow(dict(row,quality_flags='|'.join(row['quality_flags'])))
    write(folder/'field_dictionary.json',dict(time='ISO8601带时区',distance_km='km',soc_start_pct='SOC0—100',soc_end_pct='SOC0—100',duration_min='min',net_soc_pct_per_km='带符号净SOC百分点/km'))
    return result
