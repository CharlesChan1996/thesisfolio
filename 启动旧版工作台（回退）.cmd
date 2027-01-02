@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=%~dp0python\python.exe"
if not exist "%PY%" set "PY=python"
rem 旧版 pi-web 回退入口（排障用；日常请用 启动量化工作台.cmd）
"%PY%" -X utf8 scripts\launch_web.py %*
if errorlevel 1 pause
