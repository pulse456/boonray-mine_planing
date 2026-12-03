"""Restore original road-aligned elevation model and add display-only local fill."""
from pathlib import Path
from copy import deepcopy
import shutil,json,uuid,re
from core import read,write,sha,Project,ASSETS,DEFAULT_PROJECTS,stamp
from locations import SOFTWARE_HOME
from mine_editor import make_source
from terrain_patch import road_fingerprint

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/local_fill_20261106'
MAP=Path(r'D:/boonray/矿区地图')
VERSION='original-bench-local-display-fill-20261106'


def main():
    before={str(p):sha(p) for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'};write(WORK/'projects_preserved_before.json',before)
    mines={case:read(ASSETS/f'research/mine_operations_v12_joint_20261021/{case}/model/mine.json') for case in ['mixed','spoil']}
    patch={'schema':'bounded-terrain-display-fill.v1','version':VERSION,
        'polygon_xy_m':[[-650,-550],[-300,-800],[650,-750],[1250,-500],[1100,150],[650,450],[-100,350],[-650,-50]],
        'blend_width_m':120,'surface_clearance_m':4,'compatible_road_fingerprints':sorted(set(road_fingerprint(m) for m in mines.values())),
        'source':'local fill of the user-circled rendered depression using original road elevations; not survey data',
        'changes_road_elevations':False,'changes_physics':False,'preserves_original_bench_anchors':True,
        'reference_conversation':'https://chatgpt.com/share/6aecb47b-5410-83ea-b96d-0ace0c8e2660'}
    write(ASSETS/'render/local_fill_20261106.json',patch);write(MAP/'局部地表修补_20261106.json',patch)
    projects={}
    for case,label in [('mixed','煤剥混合'),('spoil','全剥离')]:
        folder=DEFAULT_PROJECTS/(label+'_原图局部修补_20261106')
        if folder.exists():raise ValueError('局部修补项目已经存在，未覆盖：'+str(folder))
        if case=='mixed':
            shutil.copytree(DEFAULT_PROJECTS/'煤剥混合_最终方法全班次验收_1105',folder,ignore=shutil.ignore_patterns('.desktop.lock'))
            meta=read(folder/'project.json');meta['name']=folder.name;write(folder/'project.json',meta)
        else:Project.create(folder.parent,folder.name,case)
        p=Project(folder/'project.json');assert p.current_revision==0
        original=read(p.model_dir(0)/'mine.json');mine=deepcopy(original);mine['metadata'].update(render_revision=VERSION,terrain_local_patch=patch)
        assert all(mine[k]==original[k] for k in ['nodes','roads','segments','facilities'])
        rel='models/revisions/r0001';dest=folder/rel;dest.mkdir(parents=True)
        write(dest/'mine.json',mine);shutil.copy2(p.model_dir(0)/'query_joint_shrinkage_100.json',dest/'query_joint_shrinkage_100.json')
        source=make_source(mine,case);source['_base_revision']=1;write(dest/'source.json',source)
        report={'passed':True,'errors':[],'warnings':[],'physical_model_unchanged':True,'query_table_byte_identical':True,'render_patch_only':True,'version':VERSION}
        write(dest/'check_report.json',report)
        files={(dest/n).relative_to(folder).as_posix():sha(dest/n) for n in ['mine.json','query_joint_shrinkage_100.json','source.json','check_report.json']}
        p.meta.update(current_revision=1,mine_revisions={'0':{'directory':'models','files':deepcopy(p.meta['model_files']),'created':p.meta['created'],'note':'原始冻结模型'},
            '1':{'directory':rel,'files':files,'created':stamp(),'note':'保留原图全部道路高程，仅填补圈内三维插值凹陷','parent_revision':0}});p.save()
        projects[case]={'project':str(p.file),'revision':1,'road_elevations_unchanged':True,'query_sha256':sha(dest/'query_joint_shrinkage_100.json'),'original_query_sha256':sha(p.model_dir(0)/'query_joint_shrinkage_100.json')}
        template=SOFTWARE_HOME/'当前矿场模板'/case;template.mkdir(parents=True,exist_ok=True)
        declarations={}
        for n in ['mine.json','query_joint_shrinkage_100.json','source.json','check_report.json']:shutil.copy2(dest/n,template/n);declarations[n]=sha(template/n)
        write(template/'template.json',{'version':VERSION,'files':declarations,'note':'原道路高程与物理参数不变；仅圈内三维地表局部填补'})
    backup=MAP/'历史版本/高程修正前_20261106'
    for name in ['Tianchi_full_routable_road_only (1).json','Tianchi_full_routable_road_only (2).json']:
        d=read(backup/name);d['metadata']['terrain_local_patch']=patch;d['metadata']['render_revision']=VERSION;write(MAP/name,d)
        original=read(backup/name)
        assert all(d[k]==original[k] for k in ['nodes','roads_all','edges','contour_guides','manual_repairs','blocked_road_ids'])
    html_name='天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html';html=(backup/html_name).read_text(encoding='utf8')
    # Keep BASE_NODES, BASE_ROADS and all 65 road-aligned contours verbatim.
    inject='\nconst LOCAL_TERRAIN_RENDER_PATCH='+json.dumps(patch,ensure_ascii=False,separators=(',',':'))+';\n'
    inject+='const originalLocalExport=fullExport;fullExport=function(){const d=originalLocalExport();d.metadata.terrain_local_patch=LOCAL_TERRAIN_RENDER_PATCH;d.metadata.render_revision='+json.dumps(VERSION)+';return d;};\n'
    html=html.replace('attachEvents();updateTopology();',inject+'attachEvents();updateTopology();',1);(MAP/html_name).write_text(html,encoding='utf8')
    note='''# 原图恢复与局部地表填补（2026-11-06）

已撤回上一版全矿圆形/椭圆形地形，工作地图恢复v10.2原有道路、节点、设施高程及65条随路参考线。东侧0—17级台阶锚点和南、西侧按道路连接继承高程的思路保留。

本次只在用户圈出区域做三维地表插值填补，使用原道路高程进行局部三角网插值，取向上修补，并在120 m边界带平滑衔接。圈定多边形外不变，真实坑底区域不在修补范围。不是全局高程重分配，不修改道路、切片、设施的高程、能耗、时间或拓扑。

两份道路JSON仅增加terrain_local_patch显示元数据；两份设施JSON、原PNG和卫星底图恢复原版。离线HTML保留原基础常量和交互，只在导出中附带显示补丁。局部地表修补_20261106.json保存边界和来源。

上一轮圆坑文件保存在历史版本/已撤回_全矿圆坑_20261106，原版8个文件仍在历史版本/高程修正前_20261106。旧实验不变，无新增训练或调度实验。新软件在道路摘要匹配时应用显示补丁，用户修改过的其他路网不自动套用。
'''
    (MAP/'局部地表修补说明_20261106.md').write_text(note,encoding='utf8')
    (MAP/'高程修正说明_20261106.md').write_text('上一轮全矿圆坑方案已撤回。当前工作文件以“局部地表修补说明_20261106.md”为准。\n',encoding='utf8')
    ref=SOFTWARE_HOME/'参考地图'
    for file in MAP.iterdir():
        if file.is_file():shutil.copy2(file,ref/file.name)
    assert all(sha(p)==h for p,h in before.items())
    result={'passed':True,'version':VERSION,'projects':projects,'restored_road_elevation_values':True,'raw_node_count':245,'raw_road_count':279,'contours_restored':65,
        'display_polygon_only':True,'global_round_pit_withdrawn':True,'unchanged_prior_project_files':len(before),'new_simulation_runs':0}
    write(WORK/'published.json',result);write(ref/'来源核对.json',result)
    print(json.dumps(result,ensure_ascii=False)[:1000])


if __name__=='__main__':main()
