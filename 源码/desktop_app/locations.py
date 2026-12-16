from pathlib import Path
import sys

APP_VERSION='6.2.1'
SOFTWARE_HOME=(Path(sys.executable).resolve().parents[2] if getattr(sys,'frozen',False)
               else Path(__file__).resolve().parents[2]/'工作台')
PROJECTS_HOME=SOFTWARE_HOME/'项目数据'
