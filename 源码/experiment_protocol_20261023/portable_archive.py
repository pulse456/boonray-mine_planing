"""Find an unchanged frozen input by its original provenance identity."""
from pathlib import Path, PureWindowsPath

BASE=Path(__file__).resolve().parents[2]/'论文冻结基线'
ORIGINS={'六策略独立元启发式比较_20261021','SSAMBCB固定种子分工况优化_20261023'}

def frozen_path(original):
    parts=PureWindowsPath(original).parts
    for i,part in enumerate(parts):
        if part in ORIGINS:
            destination=BASE.joinpath(*parts[i:]).resolve()
            if destination.is_relative_to(BASE.resolve()):
                return destination
    raise ValueError(f'冻结归档路径不属于交接索引: {original}')
