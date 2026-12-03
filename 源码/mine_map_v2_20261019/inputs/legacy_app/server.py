"""Local operating decision-support application; computation and UI share frozen models."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse,parse_qs
import argparse,json,csv,io,sys,threading,uuid,time,webbrowser,math
from collections import Counter
from operations_engine import OperatingEngine,operating_cost,W,TASK
from src.stream_json import iter_json_array
from src.centralized_dispatcher import ortools_min_cost_flow

WEB=W/'web';JOBS={};LOCK=threading.Lock();POOL=ThreadPoolExecutor(max_workers=1);ENGINE=None
REPORT=json.loads((W/'results/validation_report.json').read_text(encoding='utf8')) if (W/'results/validation_report.json').exists() else {}
META=json.loads((W/'data/extraction_summary.json').read_text(encoding='utf8')) if (W/'data/extraction_summary.json').exists() else {}
TABLE=json.loads((W/'results/query_table_30.json').read_text(encoding='utf8'))
MODEL=json.loads((W/'results/model_30.json').read_text(encoding='utf8'))
LOOKUP={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in TABLE['rows']}

def engine():
    global ENGINE
    if ENGINE is None:ENGINE=OperatingEngine()
    return ENGINE

def estimate(payload):
    truck=payload.get('truck_type','dn145');load=payload.get('payload_state','loaded')
    if truck not in {'dn145','dn105'} or load not in {'empty','loaded'}:raise ValueError('Unsupported vehicle or payload category')
    if payload.get('from_id') and payload.get('to_id'):
        route=engine().network.shortest_route(payload['from_id'],payload['to_id'],truck,load)
        return {'distance_km':route.distance_m/1000,'travel_time_min':route.travel_time_min,'soc_delta_pct':route.soc_delta_pct,
                'equivalent_energy_kwh_assumed':route.soc_delta_pct*({'dn145':850,'dn105':620}[truck])/100,
                'segment_count':len(route.segment_ids),'source_distance_m':route.source_distance_m,'basis':'calibrated route estimate; nominal capacity conversion'}
    km=float(payload.get('distance_km',0));g=payload.get('grade_pct');g=float(g) if g not in (None,'') else None
    if not 0<km<=1000 or (g is not None and not -20<=g<=20):raise ValueError('Distance or grade outside supported scenario range')
    direction=payload.get('direction','ab');gc='unknown' if g is None else 'down' if g< -2 else 'up' if g>2 else 'flat'
    cells=[tuple(c) for c in MODEL['cells']];k=cells.index((load,gc,direction));rate=max(0,MODEL['coefficients'][k])*(.92 if truck=='dn105' else 1)
    return {'distance_km':km,'travel_time_min':km*MODEL['time_coefficients_min_per_km'][k],'soc_delta_pct':km*rate,
            'equivalent_energy_kwh_assumed':km*rate*({'dn145':850,'dn105':620}[truck])/100,
            'condition':[truck,load,gc,direction],'basis':'similar-condition scenario estimate, not cross-mine measurement'}

def run_job(job_id,payload):
    try:
        policies=payload.get('policies',['fixed_0p050','ss_ambc']);reps=int(payload.get('replicates',1))
        if not 1<=reps<=20 or not policies or len(policies)>3:raise ValueError('Unsupported number of policies or repetitions')
        config=payload.get('scenario',{});allowed={'truck_count','shovel_count','station_count','battery_packs_per_station','shift_min','energy_factor'}
        if set(config)-allowed:raise ValueError('Unsupported scenario input')
        for key in ['truck_count','shovel_count','station_count','battery_packs_per_station']:
            value=config.get(key)
            if value is not None and (isinstance(value,bool) or float(value)!=int(value)):
                raise ValueError('资源数量必须是整数')
        variants=list({json.dumps(v,sort_keys=True):v for v in [config]+[{**config,**v} for v in payload.get('scenario_variants',[])]}.values())
        if len(variants)>5:raise ValueError('单次最多比较五组资源配置')
        for variant in variants:
            if set(variant)-allowed:raise ValueError('Unsupported variant input')
            for key in ['truck_count','shovel_count','station_count','battery_packs_per_station']:
                value=variant.get(key)
                if value is not None and (isinstance(value,bool) or float(value)!=int(value)):raise ValueError('资源数量必须是整数')
        target=payload.get('target_tons');target=float(target) if target not in (None,'') else None
        if target is not None and (not math.isfinite(target) or target<=0):raise ValueError('目标运量必须为正有限数')
        total=len(policies)*reps*len(variants);results=[]
        with LOCK:JOBS[job_id]['total']=total
        for variant in variants:
            for p in policies:
                for j in range(reps):
                    r=engine().run(p,seed=20271441+j,**variant)
                    # Legacy KPI presentation used the nominal shift constant. Physical
                    # execution and cost already use parameters; normalize export metadata.
                    r['kpi']['shift_minutes']=r['parameters']['shift_min']
                    r['cost']=operating_cost(r,payload.get('cost_parameters',{}))
                    r['target_tons']=target;r['target_met']=r['kpi']['total_tons']>=target if target is not None else None
                    r['eligible_for_recommendation']=r['audit']['passed'] and r['target_met'] is not False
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
        k=r['kpi'];c=r['cost'];rows.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in [r['parameters']['policy'],r['parameters']['seed'],k['total_tons'],k['swap_count'],round(k['equivalent_energy_kwh_assumed'],2),round(k['truck_queue_min'],2),c['accounted_cost_per_t'] if c['accounted_cost_per_t'] is not None else '未计入',r['audit']['passed']])+'</tr>')
    return '<!doctype html><meta charset="utf-8"><title>运营方案分析报告</title><style>body{font:16px sans-serif;max-width:1100px;margin:40px auto}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:10px}pre{white-space:pre-wrap}</style><h1>矿用电动载运装备运营方案分析报告</h1><p>电耗为配置容量换算值，费用为所填参数条件下的测算值。</p><h2>模型与输入</h2><pre>'+html.escape(json.dumps({'model_sha256':result['model_sha256'],'input':result['input']},ensure_ascii=False,indent=2))+'</pre><h2>方案结果</h2><table><tr><th>方案</th><th>种子</th><th>运量 t</th><th>换电次数</th><th>换算电耗 kWh</th><th>等待 truck-min</th><th>已计入费用/吨</th><th>回放通过</th></tr>'+''.join(rows)+'</table>'

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(WEB),**kwargs)
    def log_message(self,format,*args):pass
    def send_json(self,status,payload):
        raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        u=urlparse(self.path);query=parse_qs(u.query)
        try:
            if u.path=='/api/overview':
                return self.send_json(200,{'title':'矿用电动载运装备运营决策支持','version':'1.0','data':META,'validation':REPORT.get('scales',{}),
                                          'split':REPORT.get('split',{}),'solver_backend':'ortools_min_cost_flow' if ortools_min_cost_flow is not None else 'fallback',
                                          'resources':{'shovels':[f'EX{i:02d}' for i in range(1,11)],'stations':[f'BS{i}' for i in range(1,6)],'nodes':['PARK','COAL_DUMP','SPOIL_DUMP']+[f'EX{i:02d}' for i in range(1,11)]+[f'BS{i}' for i in range(1,6)]}})
            if u.path=='/api/slices':
                payload=query.get('payload',['loaded'])[0];truck=query.get('truck',['dn145'])[0];direction=query.get('direction',['ab'])[0]
                selected=[r for r in TABLE['rows'] if r['payload_state']==payload and r['truck_type']==truck and r['direction']==direction]
                offset=max(0,int(query.get('offset',[0])[0]));limit=min(500,max(1,int(query.get('limit',[50])[0])))
                return self.send_json(200,{'total':len(selected),'rows':selected[offset:offset+limit],'model':TABLE['metadata']})
            if u.path=='/api/map':
                j=json.loads((TASK/'web/viewer_data.json').read_text(encoding='utf8'))
                b=j['bounds'];cx=b['min_lon'];cy=b['min_lat'];scale=111320*math.cos(math.radians(cy))
                xy=lambda x,y:[round((x-cx)*scale,2),round((y-cy)*111320,2)]
                rows=[]
                for s in j['segments']:
                    r=LOOKUP[(s['segment_id'],'ab','dn145','loaded')]
                    rows.append({'id':s['segment_id'],'a':xy(s['x1'],s['y1']),'b':xy(s['x2'],s['y2']),
                                 'grade':r.get('grade_pct'),'soc':r['soc_delta_pct'],'source':r['source']})
                fs=[{'type':f['category'],'polygon':[xy(p['x'],p['y']) for p in f['polygon']]} for f in j['facilities'] if f.get('polygon')]
                return self.send_json(200,{'segments':rows,'facilities':fs,'coordinates':'anonymous local metres','model_sha256':engine().table_hash})
            if u.path.startswith('/api/jobs/'):
                job_id=u.path.rsplit('/',1)[1]
                with LOCK:job=JOBS.get(job_id)
                if job is None:return self.send_json(404,{'error':'未知计算任务'})
                return self.send_json(200,job)
            if u.path.startswith('/api/export/'):
                parts=u.path.split('/');job=JOBS.get(parts[3]);kind=query.get('format',['json'])[0]
                if not job or job['state']!='complete':return self.send_json(409,{'error':'结果尚未就绪'})
                result=job['result']
                if kind=='html':raw=report_html(result).encode();ctype='text/html';ext='html'
                elif kind=='csv':
                    s=io.StringIO();writer=csv.writer(s);writer.writerow(['policy','seed','tons','swap_count','equivalent_kwh_assumed','queue_min','cost_per_t_parameterized','audit_passed','truck_count','shovel_count','station_count','packs_per_station','target_tons','target_met'])
                    for r in result['results']:writer.writerow([r['parameters']['policy'],r['parameters']['seed'],r['kpi']['total_tons'],r['kpi']['swap_count'],r['kpi']['equivalent_energy_kwh_assumed'],r['kpi']['truck_queue_min'],r['cost']['accounted_cost_per_t'],r['audit']['passed'],r['parameters']['truck_count'],r['parameters']['shovel_count'],r['parameters']['station_count'],r['parameters']['battery_packs_per_station'],r['target_tons'],r['target_met']])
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
                        'status':'导入与结构检查完成；运营估算使用冻结工况库'}
                (folder/(dest.stem+'_quality.json')).write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
                return self.send_json(200,report)
            if size>1024**2:raise ValueError('配置请求过大')
            data=json.loads(self.rfile.read(size).decode() or '{}')
            if u.path=='/api/estimate':return self.send_json(200,estimate(data))
            if u.path=='/api/run':
                job_id=uuid.uuid4().hex
                with LOCK:JOBS[job_id]={'state':'running','completed':0,'total':len(data.get('policies',['fixed_0p050','ss_ambc']))*int(data.get('replicates',1))}
                POOL.submit(run_job,job_id,data);return self.send_json(202,{'job_id':job_id})
            self.send_json(404,{'error':'未知接口'})
        except Exception as exc:self.send_json(400,{'error':str(exc)})

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--no-browser',action='store_true');a=parser.parse_args()
    httpd=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    url=f'http://127.0.0.1:{a.port}/'
    if sys.stdout is not None:print(url,flush=True)
    if not a.no_browser:threading.Timer(1,lambda:webbrowser.open(url)).start()
    httpd.serve_forever()

if __name__=='__main__':main()
