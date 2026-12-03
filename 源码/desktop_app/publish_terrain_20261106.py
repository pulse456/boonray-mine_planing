"""Publish corrected projects, then replace backed-up map working exports."""
from pathlib import Path
from copy import deepcopy
import json,re,shutil,math,base64,io
import numpy as np
from core import Project,read,write,sha,DEFAULT_PROJECTS,ASSETS
from locations import SOFTWARE_HOME
from terrain_model import radial_elevation,sample_polyline
from mine_editor import make_source,publish
from repair_terrain_20261106 import WORK,MAP,VERSION


def corrected_source(mine,case,surface):
    s=make_source(mine,case);s['_base_revision']=0
    s['metadata'].update(elevation_revision=VERSION,terrain_surface=surface,all_elevations_simulated=True,
        current_evidence_scope='new terrain scenario; archived results retain original map')
    for node in s['nodes']:
        node['z_m']=float(radial_elevation([node['xy']],surface)[0]);node['elevation_source']=VERSION
    for road in s['roads']:
        points,frac,L=sample_polyline(road['points_m'],15);heights=radial_elevation(points,surface)
        road.update(z_start_m=float(heights[0]),z_end_m=float(heights[-1]),grade_pct=float((heights[-1]-heights[0])/L*100),elevation_source=VERSION,
            elevation_profile=[{'fraction':float(t),'z_m':float(z)} for t,z in zip(frac,heights)])
    return s


def update_html(text,raw,mixed,surface):
    def update_constant(name,value,source):
        pat=r'(const '+name+r'=)(.*?)(;\s*\n)'
        out,count=re.subn(pat,lambda m:m[1]+json.dumps(value,ensure_ascii=False,separators=(',',':'))+m[3],source,count=1)
        assert count==1,name
        return out
    nodes={n['id']:n for n in raw['nodes']};roads={r['id']:r for r in raw['roads_all']}
    oldnodes=json.loads(re.search(r'const BASE_NODES=(.*?);\s*\n',text).group(1));oldroads=json.loads(re.search(r'const BASE_ROADS=(.*?);\s*\n',text).group(1))
    for n in oldnodes:n['z']=nodes[n['id']]['z_sim_rel_m']
    for r in oldroads:
        a=roads[r['id']];r.update(z0=a['z_start_sim_rel_m'],z1=a['z_end_sim_rel_m'],elevation_profile=a['elevation_profile'],elevation_source=VERSION)
    text=update_constant('BASE_NODES',oldnodes,text);text=update_constant('BASE_ROADS',oldroads,text);text=update_constant('CONTOURS',raw['contour_guides'],text)
    helper='''function correctedRoadHeight(r,t){const p=r.elevation_profile;if(!p||p.length<2)return r.z0+(r.z1-r.z0)*t;for(let i=1;i<p.length;i++){if(t<=p[i].fraction){const a=p[i-1],b=p[i];return a.z_m+(b.z_m-a.z_m)*(t-a.fraction)/Math.max(1e-12,b.fraction-a.fraction);}}return p.at(-1).z_m;}\n'''
    text=text.replace('function getRoads()',helper+'function getRoads()',1)
    text=text.replace('road.z0+(road.z1-road.z0)*s.t','correctedRoadHeight(road,s.t)')
    text=text.replace('base.z0+(base.z1-base.z0)*snap.t','correctedRoadHeight(base,snap.t)')
    text=text.replace('z_end_sim_rel_m:r.z1,blocked:','z_end_sim_rel_m:r.z1,elevation_profile:r.elevation_profile,elevation_source:r.elevation_source,blocked:')
    injected='\nconst CORRECTED_TERRAIN_SURFACE='+json.dumps(surface,ensure_ascii=False,separators=(',',':'))+';\n'
    injected+='const priorTerrainExport=fullExport;fullExport=function(){const d=priorTerrainExport();Object.assign(d.metadata,{terrain_surface:CORRECTED_TERRAIN_SURFACE,elevation_revision:'+json.dumps(VERSION)+'});return d;};\n'
    injected+='importFacilityData('+json.dumps(mixed,ensure_ascii=False,separators=(',',':'))+');\n'
    text=text.replace('attachEvents();updateTopology();',injected+'attachEvents();updateTopology();',1)
    text=text.replace('<title>','<title>高程修正版20261106 · ',1)
    return text


def make_png(html,raw,mixed,path):
    from PIL import Image,ImageDraw,ImageFont
    encoded=re.search(r"const BACKGROUND='data:image/[^;]+;base64,([^']+)'",html).group(1)
    image=Image.open(io.BytesIO(base64.b64decode(encoded))).convert('RGB');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
    for c in raw['contour_guides']:draw.line([tuple(p) for p in c['pts']],fill=(80,220,230),width=2)
    for r in raw['roads_all']:
        h=(r['z_start_sim_rel_m']+r['z_end_sim_rel_m'])/520;color=(int(55+180*h),int(200-65*h),int(235-160*h))
        draw.line([tuple(p) for p in r['pts']],fill=color,width=4)
    for f in mixed['facilities']:
        x,y=f['px'];draw.ellipse((x-6,y-6,x+6,y+6),fill=(255,211,72),outline='black');draw.text((x+9,y-22),f['name'],font=font,fill='white',stroke_width=2,stroke_fill='black')
    draw.rectangle((0,0,image.width,50),fill=(20,42,59));draw.text((18,10),'高程修正版 2026-11-06 | 单一坑底，向东西两侧逐渐抬升 | 情景高程，非测绘',font=font,fill='white')
    image.save(path)


def main():
    surface=read(WORK/'surface.json');raw=read(WORK/'corrected_roads.json');mixed=read(WORK/'corrected_facilities_mixed.json');spoil=read(WORK/'corrected_facilities_spoil.json')
    before={str(p):sha(p) for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'};write(WORK/'projects_preserved_before.json',before)
    releases={}
    for case,label in [('mixed','煤剥混合'),('spoil','全剥离')]:
        folder=DEFAULT_PROJECTS/(label+'_高程修正版_20261106')
        if not folder.exists():
            if case=='mixed':
                shutil.copytree(DEFAULT_PROJECTS/'煤剥混合_最终方法全班次验收_1105',folder,ignore=shutil.ignore_patterns('.desktop.lock'))
                meta=read(folder/'project.json');meta['name']=folder.name;write(folder/'project.json',meta)
            else:Project.create(folder.parent,folder.name,case)
        p=Project(folder/'project.json');assert p.current_revision==0,'修正版项目已发布，未重复覆盖'
        src=corrected_source(read(p.model_dir(0)/'mine.json'),case,surface)
        revision,report=publish(p,src,'依据用户地形趋势修正：单一坑底，向东西两侧单调升高；新情景，不替代历史实验地图')
        mine=read(p.model_dir()/'mine.json');maximum=max(abs(s['grade_ab_pct']) for s in mine['segments']);assert maximum<=10.01,maximum
        releases[case]={'project':str(p.file),'revision':revision,'max_grade_pct':maximum,'report':report,
            'roads':len(mine['roads']),'slices':len(mine['segments']),'old_result_count':len(p.results()),'new_run_count':0}
    # Frozen inputs and all existing project files remain unchanged before replacing
    # the explicitly authorized map working files in their own backed-up directory.
    assert all(sha(p)==h for p,h in before.items())
    backup=MAP/'历史版本/高程修正前_20261106';assert backup.is_dir()
    for row in read(backup/'备份清单.json')['files']:assert sha(backup/row['name'])==row['sha256']
    original_html=(backup/'天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html').read_text(encoding='utf8')
    html=update_html(original_html,raw,mixed,surface)
    for name in ['Tianchi_full_routable_road_only (1).json','Tianchi_full_routable_road_only (2).json']:write(MAP/name,raw)
    write(MAP/'Tianchi_facilities_only.json',mixed);write(MAP/'Tianchi_facilities_only (1).json',spoil)
    (MAP/'天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html').write_text(html,encoding='utf8')
    make_png(html,raw,mixed,MAP/'Tianchi_road_map.png')
    note='''# 2026-11-06 高程修正说明

按用户确认的地形趋势，以坑底原煤受料点区域为低处，建立向东西两侧单调抬升的单盆地情景高程。道路平面位置、连接、方向、设施类型和数量均未改变。道路沿线高程、设施接入高程及情景等高线同步更新。

高程仍是情景假设，不是新测绘资料。相对高度范围0—260 m，沿道路采样坡度限制10%。原始8个文件已完整备份在“历史版本/高程修正前_20261106”，备份清单保留SHA-256。卫星底图工具不含高程数值，保留原文件。

根目录两份道路JSON、两份设施JSON、离线编辑地图和PNG已更新。离线地图默认载入煤剥混合设施，需要全剥离设施时导入“Tianchi_facilities_only (1).json”。新版导出保留沿路高程剖面及高程版本。

软件新增“煤剥混合_高程修正版_20261106”和“全剥离_高程修正版_20261106”项目。当前模型r0001使用修正高程及按坡度兼容性迁移的能耗/时间参数。未运行新的调度实验。历史运行仍绑定r0000旧地图，不能作为修正版运量或费用结果。新地图通过“当前地图预览”查看。
'''
    (MAP/'高程修正说明_20261106.md').write_text(note,encoding='utf8')
    write(WORK/'published.json',{'passed':True,'version':VERSION,'projects':releases,'map_working_folder':str(MAP),'backup':str(backup),
        'replaced_files':{name:sha(MAP/name) for name in ['Tianchi_full_routable_road_only (1).json','Tianchi_full_routable_road_only (2).json','Tianchi_facilities_only.json','Tianchi_facilities_only (1).json','天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html','Tianchi_road_map.png']},
        'existing_project_files_preserved':len(before),'simulation_runs':0})
    reference=SOFTWARE_HOME/'参考地图';shutil.copytree(backup,reference/'历史版本/高程修正前_20261106',dirs_exist_ok=True)
    old_provenance=reference/'来源核对.json'
    if old_provenance.exists():shutil.copy2(old_provenance,reference/'历史版本/高程修正前_20261106/软件参考地图原来源核对.json')
    for f in MAP.iterdir():
        if f.is_file():shutil.copy2(f,reference/f.name)
    write(reference/'来源核对.json',{'revision':VERSION,'current_source_folder':str(MAP),'replacement':read(WORK/'published.json'),'original_frozen_research_inputs_retained':True})
    print(json.dumps({'passed':True,'projects':{k:v['project'] for k,v in releases.items()},'map':str(MAP),'backup':str(backup)},ensure_ascii=False))


if __name__=='__main__':
    raise RuntimeError('此全矿圆坑方案已撤回。当前使用publish_local_fill_20261106.py，不应重跑此历史入口。')
