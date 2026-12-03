"""Separate computation compatibility from interface and archive packaging."""
import ast
import hashlib
import json
from functools import lru_cache
import sys

from core import ASSETS, BASE, read, sha

COMPUTE_FILES = ('worker.py','model_runtime.py','core.py','mine_editor.py','terrain_model.py','road_traffic.py')
OPERATING_FUNCTIONS = ('selected_facilities','road_directions','preflight')


def hash_data(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def source_manifest(folder):
    tree = ast.parse((folder/'operations.py').read_text(encoding='utf-8-sig'))
    functions = {node.name:node for node in tree.body if isinstance(node,ast.FunctionDef)}
    return {**{key:sha(folder/key) for key in COMPUTE_FILES},
            **{name:hash_data(ast.dump(functions[name],include_attributes=False)) for name in OPERATING_FUNCTIONS}}


@lru_cache(maxsize=1)
def identities():
    manifest = read(ASSETS/'calculation_manifest.json') if getattr(sys,'frozen',False) else source_manifest(BASE)
    legacy_file = ASSETS/'calculation_compatibility.json'
    legacy = read(legacy_file) if legacy_file.is_file() else {}
    if legacy.get('manifest') != manifest:
        return manifest,[]
    return manifest,legacy['adapters']


def computation_signatures(project, scenario, revision=None):
    revision = project.current_revision if revision is None else revision
    folder = project.model_dir(revision)
    manifest, aliases = identities()
    info = dict(bundle=project.meta['bundle_id'], scenario=scenario, case=project.meta['case'],
                mine=sha(folder/'mine.json'), query=sha(folder/'query_joint_shrinkage_100.json'),
                policy=sha(ASSETS/f'{project.meta["case"]}_policy.json'))
    from vehicle_load import signature_inputs
    profile=signature_inputs(scenario)
    if profile:
        info['vehicle_load']=dict(profile=profile,adapter=read(ASSETS/'native_code_manifest.json')['vehicle_load.py'] if getattr(sys,'frozen',False)
                                  else sha(BASE/'vehicle_load.py'))
        aliases=[]
    from shovel_mobility import scenario_rate
    if scenario_rate(scenario):
        info['local_shovel_mobility']={
            name:(read(ASSETS/'native_code_manifest.json')[name] if getattr(sys,'frozen',False) else sha(BASE/name))
            for name in ('shovel_mobility.py','shovel_runtime.py')}
        aliases=[]
    canonical = hash_data(dict(info, revision=revision, original_mine=sha(project.model_dir(0)/'mine.json'),
                               computation=manifest, schema='physical-calculation.v1'))
    return (canonical,*(hash_data(dict(info,adapter=adapter)) for adapter in aliases))


def archive_compatible_versions(home):
    """Capture released adapters once, while their unchanged computing sources can be compared."""
    versions = ('5_1_5','5_2','5_2_1','5_2_2','5_2_3','5_2_4','5_2_5','5_2_6')
    old_operations = '1a261376d7067ada8838b26b0a254187ffe82e4d6634536b24b9ccc445d6794a'
    # V5.2.2's worker only lacks the incidents argument in the research audit branch.
    # Its SS-AMBC setup and run bytecode were checked against V5.2.6.
    old_worker = 'c16b1136a635d9544940c0a340be4512bb73ac93414af4f4c43076a85add53b8'
    workers = {sha(BASE/'worker.py'),old_worker}
    compatible = ASSETS/'calculation_compatibility.json'
    snapshot = source_manifest(BASE)
    if compatible.is_file() and read(compatible)['manifest']!=snapshot:
        raise ValueError('计算依赖已变化，不能刷新旧签名')
    adapters = []
    for version in versions:
        assets = home/'程序'/f'矿山运营决策工作台_V{version}'/'assets'
        adapter = read(assets/'native_code_manifest.json')
        if (any(adapter[key]!=sha(BASE/key) for key in COMPUTE_FILES if key!='worker.py')
                or adapter['worker.py'] not in workers or adapter['operations.py']!=old_operations
                or any(sha(assets/name)!=sha(ASSETS/name) for name in ('manifest.json','mixed_policy.json','spoil_policy.json'))):
            raise ValueError(f'历史版本 V{version} 的计算代码或资产不一致')
        adapters.append(adapter)
    adapters.extend({'worker.py':worker,'model_runtime.py':sha(BASE/'model_runtime.py'),'operations.py':old_operations}
                    for worker in sorted(workers))
    return dict(manifest=snapshot,versions=versions,adapters=adapters)


if __name__ == '__main__':
    from core import write
    from locations import SOFTWARE_HOME
    write(ASSETS/'calculation_compatibility.json',archive_compatible_versions(SOFTWARE_HOME))
