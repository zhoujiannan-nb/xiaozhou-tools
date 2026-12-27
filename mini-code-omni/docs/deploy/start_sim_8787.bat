@echo off
rem Static server for the single-file 3D simulator (http://127.0.0.1:8787/).
setlocal
set HERE=%~dp0
set MINI_ROOT=%HERE%..\..
set SIM_ROOT=%HERE%..\..\..\robot-home-sim
if not exist "%MINI_ROOT%\build\omni\logs" mkdir "%MINI_ROOT%\build\omni\logs"
cd /d "%SIM_ROOT%"
node server.mjs 8787 >> "%MINI_ROOT%\build\omni\logs\sim-8787.log" 2>&1
