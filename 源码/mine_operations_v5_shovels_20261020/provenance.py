"""Resolve frozen-source identities after the archive is moved to another folder."""
from pathlib import Path,PureWindowsPath
OLD=Path(__file__).resolve().parent.parent/'mine_operations_v3_20261020'
def source_path(original_path):
    parts=PureWindowsPath(original_path).parts
    index=parts.index('mine_operations_v3_20261020')
    return OLD.joinpath(*parts[index+1:])
