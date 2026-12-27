@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=%~dp0python\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -X utf8 scripts\launch_workbench.py %*
if errorlevel 1 pause
