"""Local operating decision-support application; computation and UI share frozen models."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse,parse_qs
import argparse,json,csv,io,sys,threading,uuid,time,webbrowser,math,copy
from collections import Counter
from operations_engine import OperatingEngine,operating_cost,W,TASK
from src.stream_json import iter_json_array
from src.centralized_dispatcher import ortools_min_cost_flow

WEB=W/'web';JOBS={};LOCK=threading.Lock();POOL=ThreadPoolExecutor(max_workers=1);ENGINE=None
REPORT=json.loads((W/'results/validation_report.json').read_text(encoding='utf8')) if (W/'results/validation_report.json').exists() else {}
META=json.loads((W/'data/extraction_summary.json').read_text(encoding='utf8')) if (W/'data/extraction_summary.json').exists() else {}
TABLE=json.loads((W/'model/query_joint_shrinkage_100.json').read_text(encoding='utf8'))
MODEL=json.loads((W/'model/frozen_donor_model.json').read_text(encoding='utf8'))
LOOKUP={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in TABLE['rows']}
MINE=json.loads((W/'model/mine.json').read_text(encoding='utf-8'))
TRANSFER=json.loads((W/'results/map_transfer_audit.json').read_text(encoding='utf-8'))
META['slices']['30']=len(MINE['segments'])


def engine():
    global ENGINE
    if ENGINE is None:ENGINE=OperatingEngine()
    return ENGINE

def estimate(payload):
    if payload.get('from_id') or payload.get('to_id'):
        if not (payload.get('from_id') and payload.get('to_id')):raise ValueError('Both route endpoints are required')
    truck=payload.get('truck_type','dn145');load=payload.get('payload_state','loaded')
    if truck!='dn145' or load not in {'empty','loaded'}:raise ValueError('V3主场景仅支持800 kWh电牛145')
    if payload.get('from_id') and payload.get('to_id'):
        route=engine().network.shortest_route(payload['from_id'],payload['to_id'],truck,load)
        return {'distance_km':route.distance_m/1000,'travel_time_min':route.travel_time_min,'soc_delta_pct':route.soc_delta_pct,
                'equivalent_energy_kwh_assumed':route.soc_delta_pct*8,
                'segment_count':len(route.segment_ids),'source_distance_m':route.source_distance_m,'basis':'frozen parameter transfer; nominal capacity conversion; not new route validation'}
    km=float(payload.get('distance_km',0));g=payload.get('grade_pct');g=float(g) if g not in (None,'') else None
    if not 0<km<=1000 or (g is not None and not -20<=g<=20):raise ValueError('Distance or grade outside supported scenario range')
    direction=payload.get('direction','ab');gc='unknown' if g is None else 'down' if g< -2 else 'up' if g>2 else 'flat'
    cells=[tuple(c) for c in MODEL['cells']];k=cells.index((load,gc,direction));rate=max(0,MODEL['coefficients'][k])*(.92 if truck=='dn105' else 1)
    return {'distance_km':km,'travel_time_min':km*MODEL['time_coefficients_min_per_km'][k],'soc_delta_pct':km*rate,
            'equivalent_energy_kwh_assumed':km*rate*8,
            'condition':[truck,load,gc,direction],'basis':'similar-condition scenario estimate, not cross-mine measurement'}

def cost_with_slots(result,parameters):
    out=operating_cost(result,parameters)
    value=parameters.get('turnover_slot_fee_per_hour')
    if value not in (None,''):
        value=float(value)
        if not math.isfinite(value) or value<0:raise ValueError('周转名额费用必须为非负有限数')
        p=result['parameters'];fee=value*p['station_count']*p['battery_packs_per_station']*p['shift_min']/60
        out['components']['turnover_slot_fee_per_hour']=fee
        out['total_accounted_cost']=(out['total_accounted_cost'] or 0)+fee
        out['accounted_cost_per_t']=out['total_accounted_cost']/result['kpi']['total_tons'] if result['kpi']['total_tons'] else None
        revenue=parameters.get('revenue_per_t')
        out['conditional_net_revenue']=float(revenue)*result['kpi']['total_tons']-out['total_accounted_cost'] if revenue is not None else None
    else:out['omitted'].append('turnover_slot_fee_per_hour')
    return out

def run_job(job_id,payload):
    try:
        policies=payload.get('policies',['fixed_0p050','ss_ambc']);reps=int(payload.get('replicates',1))
        if not 1<=reps<=20 or not policies or len(policies)>4 or len(set(policies))!=len(policies):raise ValueError('策略不应重复，重复次数应为1至20')
        if set(policies)-{'basic','fixed_0p050','ss_ambc','d3qn_mcf'}:raise ValueError('未知策略')
        config=payload.get('scenario',{});allowed={'truck_count','shovel_count','station_count','battery_packs_per_station','shift_min','energy_factor','executed_energy_factor'}
        if set(config)-allowed:raise ValueError('Unsupported scenario input')
        for key in ['truck_count','shovel_count','station_count','battery_packs_per_station']:
            value=config.get(key)
            if value is not None and (isinstance(value,bool) or float(value)!=int(value)):
                raise ValueError('资源数量必须是整数')
        variants=list({json.dumps(v,sort_keys=True):v for v in [config]+[{**config,**v} for v in payload.get('scenario_variants',[])]}.values())
        if len(variants)>5:raise ValueError('单次最多比较五组资源配置')
        for variant in variants:
            if set(variant)-allowed:raise ValueError('Unsupported variant input')
            for key,value in variant.items():
                if isinstance(value,bool) or not math.isfinite(float(value)):raise ValueError('场景参数必须为有限数值：'+key)
            for key in ['truck_count','shovel_count','station_count','battery_packs_per_station']:
                value=variant.get(key)
                if value is not None and (isinstance(value,bool) or float(value)!=int(value)):raise ValueError('资源数量必须是整数')
        target=payload.get('target_tons');target=float(target) if target not in (None,'') else None
        if target is not None and (not math.isfinite(target) or target<=0):raise ValueError('目标运量必须为正有限数')
        material_targets={}
        for key in ['coal','spoil']:
            value=payload.get('target_'+key+'_tons')
            if value not in (None,''):
                value=float(value)
                if not math.isfinite(value) or value<=0:raise ValueError('物料目标必须为正有限数')
                material_targets[key]=value
        if any(not 1<=int(v.get('truck_count',100))<=300 for v in variants):raise ValueError('车辆数量应为1至300')
        if any(not 1<=int(v.get('battery_packs_per_station',5))<=10 for v in variants):raise ValueError('本轮每站周转名额范围为1至10')
        if any(not 1<=int(v.get('shovel_count',10))<=10 or not 1<=int(v.get('station_count',5))<=5 for v in variants):raise ValueError('装载设备应为1至10，换电站应为1至5')
        if any(not 30<=float(v.get('shift_min',1260))<=4320 for v in variants):raise ValueError('班次时长应为30至4320分钟')
        if any(float(v.get('energy_factor',1))<=0 or float(v.get('executed_energy_factor',1))<=0 for v in variants):raise ValueError('能耗倍率必须为正数')
        total=len(policies)*reps*len(variants);results=[]
        with LOCK:JOBS[job_id]['total']=total
        for variant in variants:
            for p in policies:
                for j in range(reps):
                    r=engine().run(p,seed=20271441+j,include_log=True,**variant)
                    import gzip
                    replay_dir=W/'user_results'/'replays';replay_dir.mkdir(parents=True,exist_ok=True)
                    replay_path=replay_dir/(job_id+'_'+str(len(results))+'.json.gz')
                    with gzip.open(replay_path,'wt',encoding='utf-8') as rf:json.dump(r.pop('replay_log'),rf,ensure_ascii=False,separators=(',',':'))
                    r['replay_file']=str(replay_path.relative_to(W))
                    # Legacy KPI presentation used the nominal shift constant. Physical
                    # execution and cost already use parameters; normalize export metadata.
                    r['kpi']['shift_minutes']=r['parameters']['shift_min']
                    r['cost']=cost_with_slots(r,payload.get('cost_parameters',{}))
                    r['target_tons']=target;r['target_met']=r['kpi']['total_tons']>=target if target is not None else None
                    r['material_target_met']={key:r['kpi'][key+'_tons']>=value for key,value in material_targets.items()}
                    r['eligible_for_recommendation']=r['physical_audit']['passed'] and r['target_met'] is not False and all(r['material_target_met'].values())
                    results.append(r)
                    with LOCK:JOBS[job_id].update(completed=len(results),total=total)
        saved={'schema':'operating-ui-result.v1','job_id':job_id,'model_sha256':engine().table_hash,'input':payload,'results':results}
        folder=W/'user_results';folder.mkdir(exist_ok=True);(folder/(job_id+'.json')).write_text(json.dumps(saved,ensure_ascii=False),encoding='utf8')
        with LOCK:JOBS[job_id].update(state='complete',result=saved)
    except Exception as exc:
        with LOCK:JOBS[job_id].update(state='failed',error=str(exc))

def report_html(result):
    import html
    rows=[]
    for r in result['results']:
        k=r['kpi'];c=r['cost'];rows.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [r['parameters']['policy'],r['parameters']['truck_count'],r['parameters']['seed'],k['total_tons'],k['coal_tons'],k['spoil_tons'],k['swap_count'],k['swap_arrival_soc_mean_pct'],k['swap_arrival_soc_min_pct'],k['charging_minutes_mean'],k['unreturned_trucks'],round(k['equivalent_energy_kwh_assumed'],2),c['accounted_cost_per_t'] if c['accounted_cost_per_t'] is not None else '未计入',r['physical_audit']['passed'],r['audit']['passed']])+'</tr>')
    headers=['方案','车数','种子','总运输量 t','原煤卸载量 t','剥离量 t','换电次数','到站平均SOC %','到站最低SOC %','平均充电 min','未返场车','换算电耗 kWh','已计入费用/吨','完整执行','操作裕度']
    return '<!doctype html><meta charset="utf-8"><title>运营方案分析报告</title><style>body{font:16px sans-serif;max-width:1500px;margin:40px auto}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px}pre{white-space:pre-wrap}</style><h1>矿用电动载运装备运营方案分析报告</h1><p>主场景为电牛145、800 kWh、6分钟换电。充电按实际到站SOC线性计算，满充参考75分钟；每个周转名额假定配套独立充电通道，不限制整站总功率。电耗为配置容量换算值，费用为所填参数条件下的测算值。到站SOC为正仅说明未耗尽，完整执行另检查返场、资源与库存；19%操作裕度单独报告。</p><h2>模型与输入</h2><pre>'+html.escape(json.dumps({'model_sha256':result['model_sha256'],'input':result['input']},ensure_ascii=False,indent=2))+'</pre><h2>方案结果</h2><table><tr>'+''.join('<th>'+h+'</th>' for h in headers)+'</tr>'+''.join(rows)+'</table>'

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(WEB),**kwargs)
    def log_message(self,format,*args):pass
    def send_json(self,status,payload):
        raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        u=urlparse(self.path);query=parse_qs(u.query)
        try:
            if u.path=='/api/parameters':return self.send_json(200,json.loads((W/'model/scenario_defaults.json').read_text(encoding='utf-8')))
            if u.path=='/api/overview':

                return self.send_json(200,{'title':'扩展矿区线性充电与资源配置','version':'3.0','parameters':json.loads((W/'model/scenario_defaults.json').read_text(encoding='utf-8')),'data':META,'validation':REPORT.get('scales',{}),'split':REPORT.get('split',{}),'historical_validation_only':True,'migration':TRANSFER,'solver_backend':'ortools_min_cost_flow' if ortools_min_cost_flow is not None else 'fallback','resources':{'shovels':[f['id'] for f in MINE['facilities'] if f['type'] in ['coal_shovel','overburden_shovel']],'stations':[f['id'] for f in MINE['facilities'] if f['type']=='swap_station'],'nodes':[f['id'] for f in MINE['facilities']],'facilities':MINE['facilities']}})
            if u.path=='/api/slices':
                payload=query.get('payload',['loaded'])[0];truck=query.get('truck',['dn145'])[0];direction=query.get('direction',['ab'])[0]
                if truck!='dn145':raise ValueError('V3主场景仅支持电牛145')
                selected=[r for r in TABLE['rows'] if r['payload_state']==payload and r['truck_type']==truck and r['direction']==direction]
                offset=max(0,int(query.get('offset',[0])[0]));limit=min(500,max(1,int(query.get('limit',[50])[0])))
                return self.send_json(200,{'total':len(selected),'rows':selected[offset:offset+limit],'model':TABLE['metadata']})
            if u.path=='/api/map':

                lookup={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in TABLE['rows']}
                minx=min(p[0] for s in MINE['segments'] for p in s['points_m']);miny=min(p[1] for s in MINE['segments'] for p in s['points_m'])
                shift=lambda p:[p[0]-minx,p[1]-miny]
                rows=[]
                for s in MINE['segments']:
                    r=lookup[(s['segment_id'],'ab','dn145','loaded')]
                    rows.append({'id':s['segment_id'],'a':shift(s['points_m'][0]),'b':shift(s['points_m'][-1]),'geometry':[shift(p) for p in s['points_m']],'grade':r['grade_pct'],'soc':r['soc_delta_pct'],'source':r['source']})
                fs=[]
                for f in MINE['facilities']:
                    p=shift(f['xy']);fs.append({'id':f['id'],'name':f['label'],'type':f['type'],'point':p,'polygon':[[p[0]-12,p[1]-12],[p[0]+12,p[1]-12],[p[0]+12,p[1]+12],[p[0]-12,p[1]+12]]})
                return self.send_json(200,{'segments':rows,'facilities':fs,'coordinates':'local metres','model_sha256':engine().table_hash})
            if u.path=='/api/mine':return self.send_json(200,{'metadata':MINE['metadata'],'facilities':MINE['facilities'],'roads':MINE['roads']})
            if u.path=='/api/mapping':
                segment_id=query.get('segment_id',[''])[0]
                if not segment_id:return self.send_json(400,{'error':'segment_id is required'})
                data=json.loads((W/'model/slice_mapping.json').read_text(encoding='utf-8'))
                parts=[x for x in data['parts'] if x['new_segment_id']==segment_id]
                return self.send_json(200 if parts else 404,{'segment_id':segment_id,'parts':parts,'not_new_measurements':True})
            if u.path.startswith('/api/jobs/'):
                job_id=u.path.rsplit('/',1)[1]
                with LOCK:job=JOBS.get(job_id)
                if job is None and len(job_id)==32 and all(c in '0123456789abcdef' for c in job_id):
                    stored=W/'user_results'/(job_id+'.json')
                    if stored.exists():job={'state':'complete','completed':0,'total':0,'result':json.loads(stored.read_text(encoding='utf-8'))}
                if job is None:return self.send_json(404,{'error':'未知计算任务'})
                return self.send_json(200,job)
            if u.path.startswith('/api/export/'):
                parts=u.path.split('/');job=JOBS.get(parts[3]);kind=query.get('format',['json'])[0]
                if not job or job['state']!='complete':return self.send_json(409,{'error':'结果尚未就绪'})
                result=job['result']
                if kind=='html':raw=report_html(result).encode();ctype='text/html';ext='html'
                elif kind=='csv':
                    s=io.StringIO();writer=csv.writer(s);writer.writerow(['policy','seed','total_haul_tons','coal_unloaded_tons','overburden_tons','swap_count','equivalent_kwh_assumed','queue_min','cost_per_t_parameterized','operating_margin_audit_passed','physical_complete_audit_passed','truck_count','shovel_count','station_count','packs_per_station','target_tons','target_met','arrival_mean_soc_pct','arrival_min_soc_pct','mean_charge_minutes','unreturned_trucks'])
                    for r in result['results']:writer.writerow([r['parameters']['policy'],r['parameters']['seed'],r['kpi']['total_tons'],r['kpi']['coal_tons'],r['kpi']['spoil_tons'],r['kpi']['swap_count'],r['kpi']['equivalent_energy_kwh_assumed'],r['kpi']['truck_queue_min'],r['cost']['accounted_cost_per_t'],r['audit']['passed'],r['physical_audit']['passed'],r['parameters']['truck_count'],r['parameters']['shovel_count'],r['parameters']['station_count'],r['parameters']['battery_packs_per_station'],r['target_tons'],r['target_met'],r['kpi']['swap_arrival_soc_mean_pct'],r['kpi']['swap_arrival_soc_min_pct'],r['kpi']['charging_minutes_mean'],r['kpi']['unreturned_trucks']])
                    raw=('\ufeff'+s.getvalue()).encode();ctype='text/csv';ext='csv'
                else:raw=json.dumps(result,ensure_ascii=False,indent=2).encode();ctype='application/json';ext='json'
                self.send_response(200);self.send_header('Content-Type',ctype+'; charset=utf-8');self.send_header('Content-Disposition',f'attachment; filename="operating-result.{ext}"');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if u.path=='/':self.path='/index.html'
            return super().do_GET()
        except Exception as exc:self.send_json(400,{'error':str(exc)})
    def do_POST(self):
        u=urlparse(self.path);origin=self.headers.get('Origin')
        if origin and origin!=f'http://{self.headers.get("Host")}':return self.send_json(403,{'error':'只接受本地应用请求'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if u.path=='/api/import':
                if not 0<size<=1024**3:raise ValueError('文件为空或超过1GB')
                name=Path(parse_qs(u.query).get('name',['import.json'])[0]).name
                if Path(name).suffix.lower() not in {'.json','.csv'}:raise ValueError('仅支持JSON或CSV')
                folder=W/'imports';folder.mkdir(exist_ok=True);dest=folder/(uuid.uuid4().hex+Path(name).suffix)
                with dest.open('wb') as f:
                    remaining=size
                    while remaining:
                        chunk=self.rfile.read(min(1024*1024,remaining))
                        if not chunk:raise ValueError('上传中断')
                        f.write(chunk);remaining-=len(chunk)
                counts=Counter();dates=set();fields=set()
                if dest.suffix=='.json':
                    for task in iter_json_array(dest):
                        counts['tasks']+=1;fields.update(task);counts['gps_points']+=len(task.get('rt_message') or [])
                        if task.get('actual_start_time'):dates.add(task['actual_start_time'][:10])
                else:
                    with dest.open(encoding='utf-8-sig',newline='') as f:
                        for row in csv.DictReader(f):counts['tasks']+=1;fields.update(row)
                if not counts['tasks']:raise ValueError('未发现任务记录，需JSON任务数组或CSV表头')
                required={'task_id','rt_message','actual_start_time','actual_end_time'} if dest.suffix=='.json' else {'task_id','vehicle','date','distance_km','soc_delta_pct','payload_state'}
                if required-set(fields):raise ValueError('缺少必要字段：'+','.join(sorted(required-set(fields))))
                report={'name':name,'counts':dict(counts),'dates':sorted(dates),'fields':sorted(fields),'model_changed':False,
                        'status':'结构检查完成；使用迁移冻结工况库，不自动标定或扩充路网'}
                (folder/(dest.stem+'_quality.json')).write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
                return self.send_json(200,report)
            if size>1024**2:raise ValueError('配置请求过大')
            data=json.loads(self.rfile.read(size).decode() or '{}')
            if u.path=='/api/estimate':return self.send_json(200,estimate(data))
            if u.path=='/api/charge':
                from charging import charging_minutes
                soc=float(data['soc_pct']);minutes=charging_minutes(soc)
                return self.send_json(200,{'soc_pct':soc,'battery_capacity_kwh':800,'reference_power_kw':640,'swap_service_min':6,'charge_minutes':minutes,'slot_recovery_from_swap_start_min':6+minutes,'charging_start':'swap completion','scope':'linear reference, not measured charging curve'})
            if u.path=='/api/reprice':
                original=data.get('job_id','')
                if len(original)!=32 or any(c not in '0123456789abcdef' for c in original):raise ValueError('无效任务ID')
                with LOCK:old=JOBS.get(original)
                if old and old['state']=='complete':saved=copy.deepcopy(old['result'])
                else:
                    path=W/'user_results'/(original+'.json')
                    if not path.exists():raise ValueError('未找到已完成结果')
                    saved=json.loads(path.read_text(encoding='utf-8'))
                costs=data.get('cost_parameters',{})
                for row in saved['results']:row['cost']=cost_with_slots(row,costs)
                job_id=uuid.uuid4().hex;saved.update(job_id=job_id,derived_from_job=original,simulation_rerun=False)
                saved['input']['cost_parameters']=costs
                folder=W/'user_results';folder.mkdir(exist_ok=True)
                (folder/(job_id+'.json')).write_text(json.dumps(saved,ensure_ascii=False,allow_nan=False),encoding='utf-8')
                with LOCK:JOBS[job_id]={'state':'complete','completed':len(saved['results']),'total':len(saved['results']),'result':saved}
                return self.send_json(200,saved)
            if u.path=='/api/run':
                job_id=uuid.uuid4().hex
                with LOCK:JOBS[job_id]={'state':'running','completed':0,'total':len(data.get('policies',['fixed_0p050','ss_ambc']))*int(data.get('replicates',1))}
                POOL.submit(run_job,job_id,data);return self.send_json(202,{'job_id':job_id})
            self.send_json(404,{'error':'未知接口'})
        except Exception as exc:self.send_json(400,{'error':str(exc)})

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8767);parser.add_argument('--no-browser',action='store_true');a=parser.parse_args()
    httpd=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    url=f'http://127.0.0.1:{a.port}/'
    if sys.stdout is not None:print(url,flush=True)
    if not a.no_browser:threading.Timer(1,lambda:webbrowser.open(url)).start()
    httpd.serve_forever()

if __name__=='__main__':main()
