"""Install the tested research workspace and retain the prior executable."""
import os
import shutil
from pathlib import Path

from core import BASE, read, sha, write
from locations import SOFTWARE_HOME

WORK = BASE / 'verification/study_20261119'
NAME = '矿山运营决策工作台_当前版'


def verify_unchanged(paths):
    for path, expected in paths.items():
        if sha(Path(path)) != expected:
            raise ValueError(f'源文件已变化：{path}')


def main():
    root = SOFTWARE_HOME.resolve()
    staged = (root / '更新暂存/V4_3研究实验' / NAME).resolve(strict=True)
    current = (root / '程序' / NAME).resolve(strict=True)
    backup = (root / '更新暂存/V4_2_研究实验升级前程序').resolve()
    if not all(p.is_relative_to(root) and p != root for p in (staged, current, backup)):
        raise ValueError('程序更新路径超出软件目录。')
    if backup.exists():
        raise FileExistsError(backup)
    study = read(WORK / 'packaged/report.json')
    replay = read(WORK / 'replay/report.json')
    assert study['passed'] and study['packaged'] and study['project']
    assert replay['passed'] and replay['packaged'] and not replay.get('qml_errors')
    manifest = read(staged / 'assets/native_code_manifest.json')
    verify_unchanged({BASE / name: digest for name, digest in manifest.items()})
    verify_unchanged({staged / name: digest for name, digest in manifest.items() if name.startswith('assets/')})
    verify_unchanged({staged / '_internal' / name: digest for name, digest in manifest.items() if name.startswith('qml/')})
    protected = read(WORK / 'protected.json')
    archive = read(staged / 'assets/study_archive/archive.json')
    frozen_files = {BASE.parent / name: digest for name, digest in archive['sources'].items()}
    prior_unchanged = ('core.py', 'worker.py', 'model_runtime.py', 'mine_editor.py',
                       'operations.py', 'view3d.py', 'terrain_model.py', 'terrain_patch.py')
    for name in prior_unchanged:
        assert sha(BASE / name) == sha(root / '源码' / name), name
    verify_unchanged(protected)
    verify_unchanged(frozen_files)
    shutil.copy2(root / '软件使用说明书.docx', staged)
    shutil.copytree(root / '依赖许可', staged / '依赖许可', dirs_exist_ok=True)
    shutil.copy2(BASE / 'RELEASE_V4_3.md', staged / '研究实验使用与分析.md')
    shutil.copy2(root / '三维显示操作补充.md', staged)

    qa = root / '验收记录/研究实验接入_20261119'
    qa.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / '交付验收记录_当前版.json', qa / 'V4.2交付记录.json')
    os.replace(current, backup)
    try:
        os.replace(staged, current)
    except OSError:
        os.replace(backup, current)
        raise

    for name in ('main.py', 'ui.py', 'product_ui.py', 'study_ui.py', 'study_acceptance.py',
                 'build_windows.py', 'build_study_archive.py', 'publish_study.py', 'README.md', 'RELEASE_V4_3.md'):
        shutil.copy2(BASE / name, root / '源码' / name)
    shutil.copytree(current / 'assets/study_archive', root / '源码/assets/study_archive', dirs_exist_ok=True)
    shutil.copy2(current / 'assets/native_code_manifest.json', root / '源码/assets/native_code_manifest.json')
    shutil.copy2(BASE / 'RELEASE_V4_3.md', root / '研究实验使用与分析.md')
    shots = root / '截图/研究实验_V4_3'
    shots.mkdir(parents=True, exist_ok=True)
    for p in (WORK / 'packaged').glob('*.png'):
        shutil.copy2(p, shots)
    for name in ('packaged', 'replay'):
        shutil.copy2(WORK / name / 'report.json', qa / f'{name}.json')
    verify_unchanged(protected)
    verify_unchanged(frozen_files)
    exe = current / (NAME+'.exe')
    record = {
        'passed': True, 'version': '4.3.0', 'exe': str(exe), 'exe_sha256': sha(exe),
        'research_workspace': study, 'replay_check': replay, 'protected_files': len(protected),
        'research_source_files_checked': len(frozen_files), 'new_research_runs': 0,
        'previous_program': str(backup),
    }
    write(qa / '交付记录.json', record)
    write(root / '交付验收记录_当前版.json', record)
    print(exe)


if __name__ == '__main__':
    main()
