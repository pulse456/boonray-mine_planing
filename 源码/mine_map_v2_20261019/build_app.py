"""Adapt the existing local UI and API without changing the archived application."""
from pathlib import Path
import json,shutil
W=Path(__file__).resolve().parent;OLD=W.parent/'operations_rebuild_20261014'
if not OLD.exists():OLD=W/'inputs/legacy_app'

OVERVIEW='''
                return self.send_json(200,{'title':'矿区扩展与冻结参数迁移','version':'2.0','data':META,'validation':REPORT.get('scales',{}),'split':REPORT.get('split',{}),'historical_validation_only':True,'migration':TRANSFER,'solver_backend':'ortools_min_cost_flow' if ortools_min_cost_flow is not None else 'fallback','resources':{'shovels':[f['id'] for f in MINE['facilities'] if f['type'] in ['coal_shovel','overburden_shovel']],'stations':[f['id'] for f in MINE['facilities'] if f['type']=='swap_station'],'nodes':[f['id'] for f in MINE['facilities']],'facilities':MINE['facilities']}})
'''
MAP='''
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
'''
def main():
    shutil.copytree(OLD/'web',W/'web',dirs_exist_ok=True)
    for f in ['results/validation_report.json','data/extraction_summary.json']:
        target=W/f;target.parent.mkdir(exist_ok=True);shutil.copy2(OLD/f,target)
    shutil.copy2(OLD/'results/model_30.json',W/'model/frozen_donor_model.json')
    s=(OLD/'server.py').read_text(encoding='utf-8')
    s=s.replace("W/'results/query_table_30.json'","W/'model/query_joint_shrinkage_100.json'")
    s=s.replace("W/'results/model_30.json'","W/'model/frozen_donor_model.json'")
    point="LOOKUP={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in TABLE['rows']}"
    s=s.replace(point,point+"\nMINE=json.loads((W/'model/mine.json').read_text(encoding='utf-8'))\nTRANSFER=json.loads((W/'results/map_transfer_audit.json').read_text(encoding='utf-8'))\nMETA['slices']['30']=len(MINE['segments'])\n")
    a=s.index("                return self.send_json(200,{'title':",s.index("if u.path=='/api/overview':"));b=s.index("            if u.path=='/api/slices':",a)
    s=s[:a]+OVERVIEW+s[b:]
    a=s.index("                j=json.loads",s.index("if u.path=='/api/map':"));b=s.index("            if u.path.startswith('/api/jobs/'):",a)
    s=s[:a]+MAP+"            if u.path=='/api/mine':return self.send_json(200,{'metadata':MINE['metadata'],'facilities':MINE['facilities'],'roads':MINE['roads']})\n            if u.path=='/api/mapping':\n                segment_id=query.get('segment_id',[''])[0]\n                if not segment_id:return self.send_json(400,{'error':'segment_id is required'})\n                data=json.loads((W/'model/slice_mapping.json').read_text(encoding='utf-8'))\n                parts=[x for x in data['parts'] if x['new_segment_id']==segment_id]\n                return self.send_json(200 if parts else 404,{'segment_id':segment_id,'parts':parts,'not_new_measurements':True})\n"+s[b:]
    s=s.replace("def estimate(payload):","def estimate(payload):\n    if payload.get('from_id') or payload.get('to_id'):\n        if not (payload.get('from_id') and payload.get('to_id')):raise ValueError('Both route endpoints are required')")
    s=s.replace("'basis':'calibrated route estimate; nominal capacity conversion'","'basis':'frozen parameter transfer; nominal capacity conversion; not new route validation'")
    s=s.replace("        total=len(policies)*reps*len(variants);results=[]", "        material_targets={}\n        for key in ['coal','spoil']:\n            value=payload.get('target_'+key+'_tons')\n            if value not in (None,''):\n                value=float(value)\n                if not math.isfinite(value) or value<=0:raise ValueError('物料目标必须为正有限数')\n                material_targets[key]=value\n        if any(not 1<=int(v.get('truck_count',100))<=300 for v in variants):raise ValueError('车辆数量应为1至300')\n        total=len(policies)*reps*len(variants);results=[]")
    s=s.replace("r=engine().run(p,seed=20271441+j,**variant)", "r=engine().run(p,seed=20271441+j,include_log=True,**variant)\n                    import gzip\n                    replay_dir=W/'user_results'/'replays';replay_dir.mkdir(parents=True,exist_ok=True)\n                    replay_path=replay_dir/(job_id+'_'+str(len(results))+'.json.gz')\n                    with gzip.open(replay_path,'wt',encoding='utf-8') as rf:json.dump(r.pop('replay_log'),rf,ensure_ascii=False,separators=(',',':'))\n                    r['replay_file']=str(replay_path.relative_to(W))")
    s=s.replace("r['eligible_for_recommendation']=r['audit']['passed'] and r['target_met'] is not False", "r['material_target_met']={key:r['kpi'][key+'_tons']>=value for key,value in material_targets.items()}\n                    r['eligible_for_recommendation']=r['audit']['passed'] and r['target_met'] is not False and all(r['material_target_met'].values())")
    s=s.replace("'status':'导入与结构检查完成；运营估算使用冻结工况库'","'status':'结构检查完成；使用迁移冻结工况库，不自动标定或扩充路网'")
    s=s.replace("'policy','seed','tons','swap_count'","'policy','seed','total_haul_tons','coal_unloaded_tons','overburden_tons','swap_count'")
    s=s.replace("r['kpi']['total_tons'],r['kpi']['swap_count']","r['kpi']['total_tons'],r['kpi']['coal_tons'],r['kpi']['spoil_tons'],r['kpi']['swap_count']")
    s=s.replace("k['total_tons'],k['swap_count']","k['total_tons'],k['coal_tons'],k['spoil_tons'],k['swap_count']")
    s=s.replace('<th>运量 t</th><th>换电次数</th>','<th>总运输量 t</th><th>原煤卸载量 t</th><th>剥离量 t</th><th>换电次数</th>')
    s=s.replace("default=8765","default=8767")
    # Persist completed job lookup across local service restarts.
    s=s.replace("with LOCK:job=JOBS.get(job_id)","with LOCK:job=JOBS.get(job_id)\n                if job is None and len(job_id)==32 and all(c in '0123456789abcdef' for c in job_id):\n                    stored=W/'user_results'/(job_id+'.json')\n                    if stored.exists():job={'state':'complete','completed':0,'total':0,'result':json.loads(stored.read_text(encoding='utf-8'))}")
    compile(s,str(W/'server.py'),'exec');(W/'server.py').write_text(s,encoding='utf-8')
    js=(W/'web/app.js').read_text(encoding='utf-8')
    js=js.replace('value="200000"','value="150000"')
    js=js.replace("$('fromNode').value='EX01';$('toNode').value='COAL_DUMP';", "$('fromNode').value='FAC_001';$('toNode').value='FAC_020';")
    js=js.replace("<option>${esc(n)}</option>","<option value=\"${esc(n)}\">${esc((j.resources.facilities.find(f=>f.id===n)||{}).label||n)}</option>")
    js=js.replace('长度约30米，能耗由较长观测区间标定。','新切片使用冻结历史参数迁移；新增区域为相似工况估算。')
    js=js.replace("r.source==='configured_truck_scaling'?'车型情景缩放':'训练工况标定'","({direct_transfer:'原道路对应迁移',conditional_transfer:'条件性对应迁移',similar_condition_extrapolation:'相似工况外推',mixed_transfer:'混合迁移',low_support_fallback:'低支持回退'}[r.source]||r.source)")
    js=js.replace('offset=Math.min(5680,offset+40)','offset=Math.min(3840,offset+40)')
    js=js.replace("num(k.total_tons,0),num(k.swap_count,0)","num(k.total_tons,0),num(k.coal_tons,0),num(k.spoil_tons,0),num(k.swap_count,0)")
    js=js.replace("'运量 t','换电次数'","'总运输量 t','原煤卸载量 t','剥离量 t','换电次数'")
    js=js.replace("x.target_met===null?'未设置':x.target_met?'达成':'未达成'", "Object.values(x.material_target_met||{}).some(v=>!v)?'物料未达成':x.target_met===false?'未达成':x.target_met===true||Object.keys(x.material_target_met||{}).length?'达成':'未设置'")
    js=js.replace("f.type==='battery_station'","f.type==='swap_station'")
    js=js.replace('let xy=p=>[30+p[0]*k,370-p[1]*k];','let xy=p=>[(1100-maxx*k)/2+p[0]*k,370-p[1]*k];')
    js=js.replace("j.facilities.forEach(f=>{ctx.fillStyle=f.type==='swap_station'?'#d18f39':'#779b7c';ctx.globalAlpha=.55;ctx.beginPath();f.polygon.map(xy).forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.closePath();ctx.fill();ctx.globalAlpha=1});", "const kinds={coal_shovel:['采煤电铲','#087e78'],overburden_shovel:['剥离电铲','#bd6b35'],coal_unload:['原煤受料点','#6652a1'],spoil_dump:['排土点','#b58c3e'],swap_station:['独立换电站','#a74e7e'],parking:['停车点','#364c62']};j.facilities.forEach(f=>{let p=xy(f.point);ctx.beginPath();ctx.arc(p[0],p[1],4,0,Math.PI*2);ctx.fillStyle=kinds[f.type][1];ctx.fill();ctx.strokeStyle='white';ctx.stroke();if(!['swap_station','parking'].includes(f.type)){ctx.fillStyle='#26353f';ctx.font='11px Microsoft YaHei';ctx.fillText(f.id.slice(-3),p[0]+5,p[1]-5)}});Object.values(kinds).forEach((v,i)=>{ctx.fillStyle=v[1];ctx.fillRect(20,24+i*24,9,9);ctx.fillStyle='#26353f';ctx.font='13px Microsoft YaHei';ctx.fillText(v[0],37,33+i*24)});")
    js=js.replace('蓝色为道路；橙色为换电区域，绿色为装卸及其他设施。','蓝色为道路；圆点为设施接入位置，颜色对应六类设施，编号与查询接口一致。')
    js=js.replace("真实道路几何以匿名局部坐标展示。点击道路查看该片主配置的标定需求；空间覆盖不代表逐片实测电耗。","扩展路网使用局部米制坐标。高程为模拟值，点击道路查看参数迁移来源；地图覆盖不代表实测覆盖。")
    js=js.replace("${num(j.split.test_tasks,0)}。</p>","${num(j.split.test_tasks,0)}。</p><p>扩展路网 ${j.migration.road_count} 条道路，${j.migration.facility_count} 个设施；历史验证结果不表示扩展区域精度。</p>")
    # Material-specific targets are optional and combined with the total haul target.
    js=js.replace("<label>其他车队规模 可空", "<label>原煤卸载目标 t 可空<input id=\"targetCoal\" type=\"number\" min=\"1\"></label><label>剥离目标 t 可空<input id=\"targetSpoil\" type=\"number\" min=\"1\"></label><label>其他车队规模 可空")
    js=js.replace("scenario_variants:alternatives.map", "target_coal_tons:$('targetCoal').value===''?null:Number($('targetCoal').value),target_spoil_tons:$('targetSpoil').value===''?null:Number($('targetSpoil').value),scenario_variants:alternatives.map")
    (W/'web/app.js').write_text(js,encoding='utf-8')
    h=(W/'web/index.html').read_text(encoding='utf-8').replace('研究版本 1.0','扩展矿区版本 2.0').replace('30米切片 · 任务尺度验证','旧参数迁移 · 来源可追溯').replace('<h2>任务耗能独立验证</h2>','<h2>历史数据上的耗能验证</h2>').replace('切片值为校准估计，不是逐片实测电耗。','扩展道路采用旧参数迁移，不代表新区域已完成实测验证。')
    (W/'web/index.html').write_text(h,encoding='utf-8')
    print(json.dumps({'server':str(W/'server.py'),'map_facilities':29,'new_endpoints':['/api/mine','/api/mapping'],'existing_api_adapted':True}))
if __name__=='__main__':main()
