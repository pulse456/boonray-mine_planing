"""Download and verify versioned V5.4.0 Release assets into this checkout."""
import argparse
import gzip
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
import subprocess
import tempfile
from zipfile import ZipFile

REPO = 'pulse456/boonray-mine_planing'
TAG = 'v5.4.0'
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = {'windows', 'projects', 'workbench-runs', 'docs-media'}
DEVELOPER = RUNTIME | {'desktop-assets', 'offline-dev', 'frozen-baseline', 'original-maps'}


def sha(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def destination(name):
    rel = PurePosixPath(name)
    if rel.is_absolute() or '..' in rel.parts or '.git' in rel.parts or '\\' in name or ':' in name:
        raise ValueError(f'附件内部路径无效：{name}')
    result = ROOT.joinpath(*rel.parts).resolve()
    if not result.is_relative_to(ROOT):
        raise ValueError(f'附件路径超出当前仓库：{name}')
    return result


def hydrate(target, expected_hash, read_source, size=None):
    if target.is_file() and sha(target) == expected_hash:
        return
    if target.exists():
        raise FileExistsError(f'现有文件与发布数据不同，请使用干净副本：{target}')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.writing', delete=False) as handle:
        tmp = Path(handle.name)
        try:
            with read_source() as src:
                copyfileobj(src, handle, 1024 * 1024)
            handle.close()
            if (size is not None and tmp.stat().st_size != size) or sha(tmp) != expected_hash:
                raise ValueError(f'写入校验失败：{target}')
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)


def unzip(file):
    with ZipFile(file) as z:
        for entry in z.infolist():
            if entry.is_dir():
                continue
            target = destination(entry.filename)
            if target.is_file():
                # Compare the existing file to this member before any writes.
                with z.open(entry) as src:
                    expected = file_digest(src, 'sha256').hexdigest()
                if target.stat().st_size != entry.file_size or sha(target) != expected:
                    raise FileExistsError(f'现有文件与发布数据不同：{target}')
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.writing', delete=False) as handle:
                tmp = Path(handle.name)
                try:
                    with z.open(entry) as src:
                        copyfileobj(src, handle, 1024 * 1024)
                    handle.close()
                    if tmp.stat().st_size != entry.file_size:
                        raise ValueError(f'解包校验失败：{target}')
                    tmp.replace(target)
                finally:
                    tmp.unlink(missing_ok=True)


def fetch(row, cache):
    name = row['name']
    if Path(name).name != name:
        raise ValueError(f'附件名无效：{name}')
    file = cache / name
    if not file.exists():
        subprocess.run(['gh', 'release', 'download', TAG, '--repo', REPO,
                        '--pattern', name, '--dir', str(cache)], check=True)
    if file.stat().st_size != row['bytes'] or sha(file) != row['sha256']:
        raise ValueError(f'下载文件摘要不一致：{file}')
    print(f"已核验 {name}", flush=True)
    match row['format']:
        case 'zip':
            unzip(file)
        case 'gzip':
            hydrate(destination(row['target']), row['original_sha256'],
                    lambda: gzip.open(file, 'rb'), row['original_bytes'])
        case _:
            raise ValueError(f'未知附件类型：{row["format"]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=('runtime', 'developer', 'full'), default='developer')
    parser.add_argument('--only', nargs='+', help='仅获取所列数据组')
    parser.add_argument('--cache-dir', type=Path, default=ROOT / '.release-cache')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    document = json.loads((ROOT / 'release-assets.json').read_text(encoding='utf-8'))
    if (document['repo'], document['tag']) != (REPO, TAG):
        raise ValueError('发布资产索引与当前源码版本不一致')
    groups = {row['group'] for row in document['assets']}
    if args.list:
        for group in sorted(groups):
            rows = [r for r in document['assets'] if r['group'] == group]
            print(f"{group:17s}  {len(rows):2d} files  {sum(r['bytes'] for r in rows)/1024**2:9.1f} MiB")
        return
    selected = set(args.only or {'runtime': RUNTIME, 'developer': DEVELOPER, 'full': groups}[args.profile])
    if selected - groups:
        raise ValueError(f'未知数据组：{selected - groups}')
    cache = args.cache_dir.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    for row in document['assets']:
        if row['group'] in selected:
            fetch(row, cache)
    print(f'已还原 {len(selected)} 个数据组。项目放在 D 盘使用。')


if __name__ == '__main__':
    main()
