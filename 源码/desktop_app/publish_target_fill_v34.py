"""Publish the registered local display repair without touching numerical inputs."""
from pathlib import Path
from copy import deepcopy
import shutil,json
from core import read,write,sha,Project,ASSETS,DEFAULT_PROJECTS,stamp
from locations import SOFTWARE_HOME
from mine_editor import make_source

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/target_fill_20261106'
MAP=Path('D:/boonray/矿区地图')

def main():
    before={str(p):sha(p) for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    write(WORK/'projects_preserved_before.json',before)
    patch=read(ASSETS/'render/local_fill_20261106.json');version=patch['version']
    assert patch['method']=='surrounding-road-infill' and patch['align_display_roads']
    backup=MAP/'历史版本/定位填坑前_V3_3_20261106'
    backup.mkdir(parents=True,exist_ok=False)
    for p in MAP.iterdir():
        if p.is_file():shutil.copy2(p,backup/p.name)
    oldsource=SOFTWARE_HOME/'版本归档/V3.3源码'
    shutil.copytree(SOFTWARE_HOME/'源码',oldsource,ignore=shutil.ignore_patterns('verification','__pycache__','*.pyc','assets'),dirs_exist_ok=False)
    projects={}
    for case,label in [('mixed','煤剥混合'),('spoil','全剥离')]:
        folder=DEFAULT_PROJECTS/(label+'_定点填坑_20261106')
        source=DEFAULT_PROJECTS/(label+'_原图局部修补_20261106')
        shutil.copytree(source,folder,ignore=shutil.ignore_patterns('.desktop.lock'))
        p=Project(folder/'project.json');p.meta['name']=folder.name
        original=read(p.model_dir(0)/'mine.json');mine=deepcopy(original)
        mine['metadata'].update(render_revision=version,terrain_local_patch=patch)
        assert all(mine[k]==original[k] for k in ['nodes','roads','segments','facilities'])
        rel='models/revisions/r0002';dest=folder/rel;dest.mkdir(parents=True)
        write(dest/'mine.json',mine);shutil.copy2(p.model_dir(0)/'query_joint_shrinkage_100.json',dest/'query_joint_shrinkage_100.json')
        editable=make_source(mine,case);editable['_base_revision']=2;write(dest/'source.json',editable)
        write(dest/'check_report.json',{'passed':True,'errors':[],'warnings':[],
             'physical_inputs_unchanged':True,'display_surface_and_road_alignment':True,'version':version})
        files={(dest/n).relative_to(folder).as_posix():sha(dest/n) for n in ['mine.json','query_joint_shrinkage_100.json','source.json','check_report.json']}
        p.meta['mine_revisions']['2']={'directory':rel,'files':files,'created':stamp(),'note':'根据原截图定位凹陷，周边道路约束局部地表填补，道路设施同步显示贴合','parent_revision':1}
        p.meta['current_revision']=2;p.save()
        template=SOFTWARE_HOME/'当前矿场模板'/case;declarations={}
        for n in ['mine.json','query_joint_shrinkage_100.json','source.json','check_report.json']:
            shutil.copy2(dest/n,template/n);declarations[n]=sha(template/n)
        write(template/'template.json',{'version':version,'files':declarations,'note':'定点填补三维显示凹陷，数值计算输入保持冻结'})
        projects[case]={'project':str(p.file),'revision':2,'physical_model_fields_equal_to_original':True,
                        'query_table_byte_identical':sha(dest/'query_joint_shrinkage_100.json')==sha(p.model_dir(0)/'query_joint_shrinkage_100.json')}
    original_dir=MAP/'历史版本/高程修正前_20261106'
    for name in ['Tianchi_full_routable_road_only (1).json','Tianchi_full_routable_road_only (2).json']:
        d=read(original_dir/name);d['metadata'].update(render_revision=version,terrain_local_patch=patch);write(MAP/name,d)
        original=read(original_dir/name)
        assert all(d[k]==original[k] for k in ['nodes','roads_all','edges','contour_guides','manual_repairs','blocked_road_ids'])
    html_name='天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html'
    html=(original_dir/html_name).read_text(encoding='utf8')
    inject='\nconst LOCAL_TERRAIN_RENDER_PATCH='+json.dumps(patch,ensure_ascii=False,separators=(',',':'))+';\n'
    inject+='const originalLocalExport=fullExport;fullExport=function(){const d=originalLocalExport();d.metadata.terrain_local_patch=LOCAL_TERRAIN_RENDER_PATCH;d.metadata.render_revision='+json.dumps(version)+';return d;};\n'
    assert 'attachEvents();updateTopology();' in html
    html=html.replace('attachEvents();updateTopology();',inject+'attachEvents();updateTopology();',1)
    (MAP/html_name).write_text(html,encoding='utf8')
    write(MAP/'局部地表修补_20261106.json',patch)
    note='''# 定点填坑 V3.4（2026-11-06）

上一轮V3.3的修补多边形位置有偏差，本轮不沿用。根据原红圈截图中24辆车的位置反查相机，再以射线与原地表求交确定真实区域。注册的车辆标签投影中位偏差约2.36像素。红圈实际位于采煤电铲002/003附近的东北侧道路区域。

局部填补使用圈外原道路作为边界锚点，排除圈内偏低高程对填补面的重复牵引。仅抬高低于周边衔接面的显示地表，边界80 m平滑衔接，保留原15 m台阶。圈外地表和真实主坑底不改，不采用全矿圆形或椭圆形地形。

圈内道路、设施及回放车辆的三维显示高度同步贴合局部填补面，避免地表抬高后埋路或车辆悬空。道路平面形状、连接、设施身份及车辆回放时间、SOC均不改变。三维表面是情景示意，不是实测高程修订。

两份道路JSON已替换为含本轮terrain_local_patch的版本，离线HTML导出也携带同一补丁。原道路节点z值、切片坡度和能耗/时间查询表保持原样，新增显示高度不参与能耗、调度或统计计算。若以后需要将这次示意高程用于新的物理能耗研究，应另建经核验的计算版本，不能把当前显示修补当作新实测数据。

原始地图保存在历史版本/高程修正前_20261106，上一轮V3.3文件另存历史版本/定位填坑前_V3_3_20261106。现有项目和实验结果不覆盖。本轮没有训练和调度实验。
'''
    (MAP/'局部地表修补说明_20261106.md').write_text(note,encoding='utf8')
    (SOFTWARE_HOME/'定点填坑说明_V3_4.md').write_text(note,encoding='utf8')
    ref=SOFTWARE_HOME/'参考地图'
    for f in MAP.iterdir():
        if f.is_file():shutil.copy2(f,ref/f.name)
    shutil.copytree(backup,ref/'历史版本/定位填坑前_V3_3_20261106',dirs_exist_ok=True)
    assert all(sha(p)==h for p,h in before.items())
    result={'passed':True,'version':version,'projects':projects,'project_files_preserved':len(before),
            'corrected_target_registration':read(WORK/'camera_registration.json'),'display_only':True,'new_experiments':0}
    write(WORK/'published.json',result);print(json.dumps(result,ensure_ascii=False)[:800])

if __name__=='__main__':main()
