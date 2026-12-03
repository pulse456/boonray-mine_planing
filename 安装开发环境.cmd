@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
py -3.12 -c "import sys; assert sys.maxsize.bit_length()==63" >nul 2>&1
if errorlevel 1 (
  echo 请先安装开发环境目录内的 Windows x64 Python 3.12，再运行此脚本。
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv ".venv"
if errorlevel 1 (
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --no-index --require-hashes --find-links "开发环境\wheels" -r "开发环境\requirements-offline.txt"
if errorlevel 1 (
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip check
pause
