from pathlib import Path
W=Path(__file__).resolve().parent

def source_path(original):
    p=Path(original)
    if p.exists():return p
    parts=p.parts
    marker='mine_operations_v5_shovels_20261020'
    if marker not in parts:raise FileNotFoundError(original)
    alternative=W.parent.joinpath(*parts[parts.index(marker):])
    if not alternative.exists():raise FileNotFoundError(alternative)
    return alternative
