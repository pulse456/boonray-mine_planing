"""Assemble software source, existing projects and original map references under the thesis directory."""
from pathlib import Path
import shutil
from core import read,write,sha
from locations import SOFTWARE_HOME,PROJECTS_HOME


def main():
    software=SOFTWARE_HOME;software.mkdir(parents=True,exist_ok=True)
    old=Path('D:/矿山运营项目');copied=[]
    for file in old.rglob('*'):
        if not file.is_file() or file.name=='.desktop.lock' or file.suffix=='.writing':continue
        relative=file.relative_to(old);target=PROJECTS_HOME/relative
        # A second-stage project can already exist. Never overwrite it with an older copy.
        if target.exists():
            if sha(file)==sha(target):continue
            raise ValueError('旧项目目标位置存在不同文件，未覆盖：'+str(target))
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,target)
        if sha(file)!=sha(target):raise ValueError('复制期间原文件发生变化：'+str(file))
        copied.append({'source':str(file),'target':str(target),'sha256':sha(file)})
    maps=Path(r'C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray\矿区地图')
    records=[]
    for file in maps.iterdir():
        if file.is_file():
            target=software/'参考地图'/file.name;target.parent.mkdir(exist_ok=True);shutil.copy2(file,target)
            records.append({'name':file.name,'source':str(file),'sha256':sha(file),'copy_sha256':sha(target)})
    frozen=read(Path(__file__).resolve().parents[1]/'mine_map_v2_20261019/inputs/frozen_sources.json')
    expected={Path(k).name:v for k,v in frozen.items()}
    used={r['name']:r['sha256']==expected[r['name']] for r in records if r['name'] in expected}
    write(software/'参考地图/来源核对.json',{'files':records,'mixed_input_hash_matches_prior_build':used,
        'spoil_source_file':'Tianchi_facilities_only (1).json','spoil_builder':'mine_operations_v4_spoil_20261020/prepare_case.py',
        'same_road_json_content':sha(maps/'Tianchi_full_routable_road_only (1).json')==sha(maps/'Tianchi_full_routable_road_only (2).json')})
    write(software/'项目复制记录.json',{'originals_retained':True,'copied_files':copied,'new_default_projects':str(PROJECTS_HOME)})
    print({'project_files_copied':len(copied),'map_sources':len(records),'verified_mixed_inputs':used})


if __name__=='__main__':main()
