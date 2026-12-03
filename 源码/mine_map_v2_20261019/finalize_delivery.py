"""Assemble only final-version artifacts; preserve all source archives."""
from pathlib import Path
import hashlib, json, shutil, zipfile

W = Path(__file__).resolve().parent
DEST = Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\扩展矿区参数复用与论文更新_20261019')
CODE = ['build_map.py','build_runtime.py','build_app.py','build_software.py','network.py',
        'operations_engine.py','server.py','run_experiments.py','summarize_results.py',
        'replay_io.py','prepare_replay_archive.py','verify_delivery.py','test_api.py',
        'sync_thesis.py','make_figures.mjs','refresh_toc.py','polish_documents.py','check_documents.py','接口增补说明.md','使用说明.md']
REPORTS = ['map_transfer_audit.json','contract_test_report.json','validation_report.json',
           'api_test_report_8767.json','api_test_report_8768.json','experiment_manifest.json',
           'operating_progress.json','cost_analysis.json','replay_storage_audit.json',
           'thesis_revision_audit.json','document_quality_report.json']

def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def main():
    archive = json.loads((W/'results/replay_storage_audit.json').read_text(encoding='utf-8'))
    assert archive['verified_count'] == 820 and archive['lossless_all']
    qa = json.loads((W/'results/document_quality_report.json').read_text(encoding='utf-8'))
    assert qa['passed']
    portable = W/'portable_case'
    for f in CODE: shutil.copy2(W/f, portable/f)
    for folder in ['model','inputs','runtime','web','data','tests','figures']:
        shutil.copytree(W/folder, portable/folder, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for f in REPORTS: shutil.copy2(W/'results'/f, portable/'results'/f)
    requirements = 'numpy==2.2.6\nscipy==1.14.1\nnetworkx==3.4.2\nortools==9.15.6755\n'
    (portable/'requirements.txt').write_text(requirements, encoding='utf-8')
    (portable/'运行与复现说明.md').write_text(
        '# 运行与复现\n\n使用64位Python 3.12，在本目录安装`requirements.txt`。正式数据与参数已生成，无需原项目或原始GPS。\n\n'
        '先运行`python verify_delivery.py`验证文件、820次结果与一份新回放；增加`--replay-count 820`可逐份重新审计。'
        '保存的独立回放审计已覆盖全部820次。\n\n'
        '`python server.py`启动本地界面；`python run_experiments.py --workers 6`复算或续跑既有820次清单。'
        '压缩交付回放与普通日志的存储格式不同：用`replay_io.load`恢复完整日志。'
        '如直接复算，同名运行可能写回普通日志；应先复制本材料包，保留原归档及其哈希。\n\n'
        '修改基础地图可运行`build_map.py`，所有旧工况供体和训练距离支持已随包提供；地图变化后必须重新运行相关实验。'
        '仅改费用时可对结果重新计费。\n\n'
        'Word生成另需python-docx及文档渲染工具。图件生成使用Node.js与sharp。Windows成品软件已包含运行依赖，正常使用不要求安装Python。\n', encoding='utf-8')
    files={str(p.relative_to(portable)).replace('\\','/'):sha(p) for p in sorted(portable.rglob('*')) if p.is_file() and p.name!='release_manifest.json' and '__pycache__' not in p.parts}
    manifest={'schema':'expanded-mine-release.v1','version':'20261019','formal_runs':820,
              'source_replays_losslessly_restorable':True,'files':files}
    (portable/'release_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    DEST.mkdir(parents=True,exist_ok=True)
    outputs=[]
    for p in sorted((W/'delivery').glob('*.docx')):
        shutil.copy2(p,DEST/p.name);outputs.append(DEST/p.name)
    app=W/'delivery/扩展矿区运营决策支持软件_20261019.zip'
    shutil.copy2(app,DEST/app.name);outputs.append(DEST/app.name)
    screenshot=DEST/'软件地图界面.jpg'
    shutil.copy2(W/'figures/software_map.jpg',screenshot);outputs.append(screenshot)
    target=DEST/'扩展矿区模型源码及820次结果_20261019.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
        for p in sorted(portable.rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts:z.write(p,Path('扩展矿区模型与复现实验')/p.relative_to(portable))
    with zipfile.ZipFile(target) as z: assert z.testzip() is None
    outputs.append(target)
    result={'destination':str(DEST),'outputs':[{'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size} for p in outputs],
            'portable_files':len(files),'originals_overwritten':False}
    (DEST/'交付清单.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
