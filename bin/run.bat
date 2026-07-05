@echo off
REM HiSuite Backup Decryptor — Windows 启动脚本
REM 双击 run.bat 或在 cmd 里跑
chcp 65001 > nul
setlocal

set DIR=%~dp0..
cd /d "%DIR%"

set PY=python
where python > nul 2>&1
if errorlevel 1 (
  echo ❌ 找不到 python, 请先安装 Python 3.10+ 并加入 PATH
  pause
  exit /b 1
)

echo 🚀 启动 HiSuite Backup Decryptor...
echo    工程: %DIR%
"%PY%" "%DIR%\src\main_gui.py" %*

if errorlevel 1 pause
