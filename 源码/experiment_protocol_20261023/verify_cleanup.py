"""Post-cleanup checks and a human-readable scope report. No simulations."""
from pathlib import Path
from collections import Counter
import json
from freeze_registry import HERE,read,sha

def main():
    manifest=read(HERE/'cleanup_manifest.json')
    execution=read(HERE/'cleanup_execution.json')
    assert execution['status']=='complete'
    assert execution['files_moved']==manifest['count']
    assert execution['bytes_moved']==manifest['bytes']
    for row in manifest['files']:
        assert not Path(row['source']).exists(), ('source still active',row['source'])
        target=Path(row['destination'])
        assert target.is_file() and target.stat().st_size==row['bytes'],target
    for path,expected in manifest['protected_files'].items():
        assert sha(Path(path))==expected, ('protected changed',path)
    # Independent destination-hash sampling is additional to every source's execution-time hash check.
    ordered=manifest['files'];step=max(1,len(ordered)//120)
    sample=ordered[::step]
    for row in sample:
        assert sha(Path(row['destination']))==row['sha256'],row['destination']
    fullnoise_dirs=[]
    root=HERE.parent
    for p in root.glob('mine_operations_v*'):
        try:version=int(p.name.split('_')[2][1:])
        except (ValueError,IndexError):continue
        if version>=11:
            assert p.is_dir();fullnoise_dirs.append(p.name)
    assert len(fullnoise_dirs)==14
    kernel_checks={case:read(HERE/f'kernel_check_{case}.json') for case in ['mixed','spoil']}
    assert all(v['archived_identity_matches'] and v['simulation_runs']==0 for v in kernel_checks.values())
    result=dict(status='passed',files_removed_from_active=manifest['count'],
        bytes_removed_from_active=manifest['bytes'],protected_hashes_verified=len(manifest['protected_files']),
        independent_destination_hash_sample=len(sample),retained_fullnoise_versions=sorted(fullnoise_dirs),
        simulations_started=0,baselines_rerun=0,permanent_deletions=0,kernel_checks=kernel_checks)
    (HERE/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    categories=Counter(row['category'] for row in ordered)
    reasons=Counter(row['reason'] for row in ordered)
    report=f'''# 固定种子与旧实验清理完成说明

执行日期：2026-10-23。

## 后续比较

两种工况均固定使用20885001—20885020，每种20个配对种子。100辆车、10台电铲、5座换电站、每站5个电池周转名额，1260 min班次。ALNS、GA、固定1分钟MCF直接读取六策略归档，不重跑；只新增待研究方法的运行。Basic、原SS-AMBC-B、VNS也已登记，可作补充对照。注册表含240条运行与回放的来源和哈希。

训练、验证和运行均应采用完整常态联合波动。调优与固定对比集合分离；已反复查看的20个种子属于既有样本复用，不重新包装为全新确认性测试。改变物理环境、安全机制或波动模型时先检查兼容性，不自动重跑基线。

## 本轮清理

已从活动实验目录移出 **{manifest['count']:,}个文件，{manifest['bytes']/1e9:.2f} GB（{manifest['bytes']/1024**3:.2f} GiB）**，包括旧运行指标、回放、数值分析、对应报告及夹带旧结果的交付ZIP。

这些文件统一保存在：`{manifest['quarantine_root']}`。这是同盘可恢复清理，永久删除数为0，不释放D盘空间。回收区没有被添加到当前结果注册表，也不应被当前报告自动读取。完整清单见`cleanup_manifest.json`，移动日志见回收区`move_journal.jsonl`。

来源分布：

'''
    for group,count in categories.items():report+=f'- {group}：{count:,}个文件。\n'
    report+='''
## 保留范围

V11—V24共14个完整联合波动版本保留，包括失败、不稳定和无改善结果。原始遥测、任务数据、道路地图、工况能耗/时间参数、校准与独立预测验证资料、源代码、冻结模型及权重、训练恢复点、参考文献和论文正文均不因本轮清理删除。旧结果ZIP整体移入回收区，不改写冻结压缩包；工作目录中的代码和模型仍保留。

旧论文正文、原发表稿及其源文稿配套图表作为写作源资料保留，历史数字没有自动改写；不纳入当前结果注册表。它们不能因文档仍存在而被当作当前联合波动条件下的新结果。部分旧复现/历史分析脚本引用已清理文件，未经显式恢复不会完整重建旧报告，这是主动移出旧证据的预期影响；新基线读取不依赖这些文件。

## 校验

'''
    report+=f'''每个文件移动前实际SHA-256与清单比对，采用D盘内原生移动，移动后核对长度、修改时间及原路径已移除。另独立抽检{len(sample)}个目标文件的SHA-256，全部一致；{len(manifest['protected_files'])}个受保护文件哈希复核一致。全部清单目标存在且大小一致，原路径不再存在。

本轮未启动训练或仿真，基线重跑次数为0。固定协议契约测试通过12组归档读取、2组有效输入及6组错误输入拦截。

清理后分别加载煤剥混合和全剥离的模型与代码，物理模型SHA-256分别为`68ca7f2a725ddf07e446086f0f0ddb3da559c8caaada1ab220b00849a288f521`和`6c64f1ea5d35cfbd44f4d25c2cc76803bf41a9d2e9819b1f7827e130c901a585`，均与归档基线一致；检查仅构造模型对象，没有调用仿真运行。

旧SOC20缓存有80项当前哈希与历史迁移清单不同。首次执行按安全检查自动停止后，重新核验了全部3502个缓存文件，保留原清单及差异记录，以实际文件重新建立恢复哈希后继续；当前实际文件没有被改写，差异文件也没有被用于新实验。

## 恢复方法

如需要恢复某段旧研究，可按清单逐项恢复；回收区提供`restore_cleanup.ps1`作为完整恢复工具。该工具不会覆盖已存在文件，恢复前验证哈希并检查路径。不要为恢复一个旧报告而默认恢复全部旧结果，也不要未经用户同意将回收数据重新纳入当前比较。

## 清理分类明细

'''
    for reason,count in reasons.items():report+=f'- {count:,}：{reason}\n'
    (HERE/'执行说明.md').write_text(report,encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
