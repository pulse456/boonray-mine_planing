@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PROJECT=%~dp0工作台\项目数据\煤剥混合_定点填坑_20261106\project.json"
if not "%~1"=="" set "PROJECT=%~f1"
if not exist "%PROJECT%" (
  echo 找不到指定项目。
  pause
  exit /b 1
)
set "APP=%~dp0工作台\程序\矿山运营决策工作台_V5_4_0\矿山运营决策工作台_V5_4_0.exe"
if not exist "%APP%" (
  echo 找不到运行版程序，请完整解压交接包。
  pause
  exit /b 1
)
start "" "%APP%" --project "%PROJECT%"
