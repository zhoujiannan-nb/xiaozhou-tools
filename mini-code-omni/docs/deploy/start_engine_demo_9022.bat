@echo off
rem Computer-use engine for the DEMO (visible isolated Chrome window on :9333).
rem Same HTTP service on 9022 as start_engine_9022.bat, but the isolated browser
rem is a real window (OMNI_BROWSER_HEADLESS=0) so the simulator can be watched
rem live while the omni branch (7501) drives it. Input is still CDP only: the
rem host pointer/keyboard/foreground window are never touched.
set OMNI_SIDECAR=http://115.231.162.180:9012
set OMNI_BROWSER_HEADLESS=0
if not exist D:\project_ai\mini_code_omni\build\omni\logs mkdir D:\project_ai\mini_code_omni\build\omni\logs
cd /d D:\project_ai\mini_code_omni\examples\plugins\computer-use
C:\Python314\python.exe engine.py serve --port 9022 >> D:\project_ai\mini_code_omni\build\omni\logs\engine-9022.log 2>&1
