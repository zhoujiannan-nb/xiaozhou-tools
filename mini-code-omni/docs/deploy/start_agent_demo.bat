@echo off
rem One-click honest agent demo: task-decomposition agent
rem ("go to the kitchen, take the food waste bag, drop it into the green food bin").
rem Checks/starts 8787 sim page, 9022 engine, 7501 client and gpu8 sidecar/vLLM,
rem opens the visible isolated Chrome (left: sim FPV, right: 7501 Omni session page)
rem and runs the honest agent flow.
rem Usage: double-click (default: load run26 memory, task phase only, ~2-4 min)
rem        start_agent_demo.bat --full   (cold start: explore + task, ~6-7 min)
rem        start_agent_demo.bat --route  (legacy TASK 02 verbatim route demo, ~1.5 min)
rem        start_agent_demo.bat --check  (only check/start services)
title LENEO L-01 - honest agent demo
cd /d "%~dp0"
set NOPAUSE=0
for %%a in (%*) do if /i "%%a"=="--no-pause" set NOPAUSE=1
python -X utf8 omni_agent_demo.py %*
echo.
if "%NOPAUSE%"=="0" pause
