@echo off
rem Computer-use engine for the DEMO (visible isolated Chrome window on :9333).
rem Same HTTP service on 9022 as start_engine_9022.bat, but the isolated browser
rem is a real window (OMNI_BROWSER_HEADLESS=0) so the simulator can be watched
rem live while the omni branch (7501) drives it. Input is still CDP only: the
rem host pointer/keyboard/foreground window are never touched.
setlocal
set HERE=%~dp0
set MINI_ROOT=%HERE%..\..
if not defined OMNI_SIDECAR set OMNI_SIDECAR=http://127.0.0.1:9011
set OMNI_BROWSER_HEADLESS=0
if not exist "%MINI_ROOT%\build\omni\logs" mkdir "%MINI_ROOT%\build\omni\logs"
cd /d "%MINI_ROOT%\examples\plugins\computer-use"
python engine.py serve --port 9022 >> "%MINI_ROOT%\build\omni\logs\engine-9022.log" 2>&1
