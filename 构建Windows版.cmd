@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo 找不到开发环境，请先运行安装开发环境.cmd。
  pause
  exit /b 1
)
"%PY%" -B -X utf8 "%~dp0源码\desktop_app\build_windows.py" --destination "%~dp0工作台\开发构建"
if errorlevel 1 (
  pause
  exit /b 1
)
echo 构建完成，输出位于工作台\开发构建。
pause
