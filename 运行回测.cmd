@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=%~dp0python\python.exe"
if not exist "%PY%" set "PY=python"
set "CFG=%~1"
if "%CFG%"=="" set /p "CFG=配置名或 toml 路径（回车使用 configs\examples\sma_daily.toml）: "
if "%CFG%"=="" set "CFG=configs\examples\sma_daily.toml"
"%PY%" -X utf8 scripts\run_backtest.py "%CFG%"
pause
