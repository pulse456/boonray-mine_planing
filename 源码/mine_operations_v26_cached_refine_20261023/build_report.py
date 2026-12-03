from pathlib import Path
import importlib.util,sys
file=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v25_case_refine_20261023/build_report.py')
spec=importlib.util.spec_from_file_location('v25_report_source',file)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
module.R=module.DEST/'实验归档_等价缓存实现'
if __name__=='__main__':module.main()
