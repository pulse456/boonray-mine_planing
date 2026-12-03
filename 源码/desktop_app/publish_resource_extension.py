"""Publish a completed V12 extension as a data-only update to V5.2.1."""
import hashlib
import json
import math
from statistics import mean

from core import read, sha
from extend_resource_matrix import ARCHIVE, OUT, SOURCE
from locations import SOFTWARE_HOME


def indexed(matrix):
    cells={(r['case'],tuple(r['configuration']),r['method']):r for r in matrix['cells']}
    if len(cells)!=len(matrix['cells']):raise ValueError('矩阵存在重复单元')
    return cells


def write_bytes(path,data):
    pending=path.with_suffix(path.suffix+'.updating')
    pending.write_bytes(data)
    pending.replace(path)


def publish():
    candidate_path=OUT/'resource_matrix.json'
    candidate=read(candidate_path);old=read(OUT/'base_resource_matrix.json')
    completed=read(OUT/'completed.json')
    if len(completed['runs'])!=180 or sha(OUT/'completed.json')!=candidate['extension']['archive_sha256']:
        raise ValueError('补测总表不完整或摘要不匹配')
    for name,digest in completed['source_digests'].items():
        if sha(SOURCE/name)!=digest:raise ValueError('原始归档摘要变化：'+name)
    baseline=indexed(old);all_cells=indexed(candidate)
    if len(baseline)!=16 or len(all_cells)!=25 or any(all_cells.get(k)!=v for k,v in baseline.items()):
        raise ValueError('候选矩阵改动了旧单元')
    seen=set()
    for cell in all_cells.values():
        entries=cell['entries']
        expected=list(range(20485001,20485021))
        if sorted(e['seed'] for e in entries)!=expected:raise ValueError('种子覆盖不完整')
        seen.update((cell['case'],tuple(cell['configuration']),cell['method'],e['seed']) for e in entries)
        if cell['counts']!=[sum(e['audit'] for e in entries),len(entries)]:
            raise ValueError('审计汇总与逐次证据不同')
        if not math.isclose(cell['tonnes'],mean(e['tonnes'] for e in entries)):
            raise ValueError('运量汇总与逐次证据不同')
        costs=[e['cost'] for e in entries if e['cost'] is not None]
        if costs and (cell['cost'] is None or not math.isclose(cell['cost'],mean(costs))):
            raise ValueError('费用汇总与逐次证据不同')
    if len(seen)!=500:raise ValueError('归档运行数不等于 500')

    version=SOFTWARE_HOME/'程序/矿山运营决策工作台_V5_2_1'
    exe=version/'矿山运营决策工作台_V5_2_1.exe'
    if not exe.is_file():raise FileNotFoundError(exe)
    package=version/'assets/study_archive/resource_matrix.json'
    manifest_file=version/'assets/native_code_manifest.json'
    existing=read(package)
    if existing not in (old,candidate):raise ValueError('已安装的矩阵与发布基底不一致')
    if read(ARCHIVE) not in (old,candidate):raise ValueError('源码资源和发布基底不一致')
    manifest=read(manifest_file)
    name='assets/study_archive/resource_matrix.json'
    content=candidate_path.read_bytes()
    allowed={sha(package),sha(OUT/'base_resource_matrix.json'),hashlib.sha256(content).hexdigest()}
    if name not in manifest or manifest[name] not in allowed:
        raise ValueError('已安装矩阵的清单摘要异常')
    write_bytes(package,content)
    write_bytes(ARCHIVE,content)
    manifest[name]=hashlib.sha256(content).hexdigest()
    write_bytes(manifest_file,json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf8'))
    if sha(package)!=sha(ARCHIVE) or sha(package)!=manifest[name]:raise ValueError('发布后摘要校验失败')
    print(f'Published {len(all_cells)} cells, {len(seen)} saved runs, preserved {len(baseline)} original cells.')


if __name__=='__main__':publish()
