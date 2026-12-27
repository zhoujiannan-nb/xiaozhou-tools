@echo off
rem Omni-branch MiniCode client (Go) with an isolated MINICODE_HOME on port 7501.
rem Port 7500 belongs to the separately running main-branch instance; do not touch it.
setlocal
set HERE=%~dp0
set MINI_ROOT=%HERE%..\..
set MINICODE_HOME=%MINI_ROOT%\build\omni\home7501
if not exist "%MINI_ROOT%\build\omni\logs" mkdir "%MINI_ROOT%\build\omni\logs"
cd /d "%MINI_ROOT%"
build\omni\mini_code_omni.exe web -p 7501 >> "%MINI_ROOT%\build\omni\logs\omni-7501.log" 2>&1
