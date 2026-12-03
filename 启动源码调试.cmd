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
set "PROJECT=%~dp0工作台\项目数据\煤剥混合_定点填坑_20261106\project.json"
if not "%~1"=="" set "PROJECT=%~f1"
if not exist "%PROJECT%" (
  echo 找不到指定项目。
  pause
  exit /b 1
)
"%PY%" -B -X utf8 "%~dp0源码\desktop_app\main.py" --project "%PROJECT%"
if errorlevel 1 pause
