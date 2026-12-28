@echo off
rem Computer-use engine for the omni branch (HTTP JSON service on 9022).
rem Talks to the mll3 vision sidecar through the local SSH forward
rem (OMNI_SIDECAR, default http://127.0.0.1:9011) and runs the isolated Chrome
rem headless (OMNI_BROWSER_HEADLESS=1): no window, no focus stealing.
setlocal
set HERE=%~dp0
set MINI_ROOT=%HERE%..\..
if not defined OMNI_SIDECAR set OMNI_SIDECAR=http://127.0.0.1:9011
set OMNI_BROWSER_HEADLESS=1
if not exist "%MINI_ROOT%\build\omni\logs" mkdir "%MINI_ROOT%\build\omni\logs"
cd /d "%MINI_ROOT%\examples\plugins\computer-use"
python engine.py serve --port 9022 >> "%MINI_ROOT%\build\omni\logs\engine-9022.log" 2>&1
