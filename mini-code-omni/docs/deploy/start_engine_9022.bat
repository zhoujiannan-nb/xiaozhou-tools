@echo off
rem Computer-use engine for the omni branch (HTTP JSON service on 9022).
rem Talks to the Qwen3.8-27B-FP8 sidecar on gpu8 (:9012) and runs the isolated
rem Chrome headless (OMNI_BROWSER_HEADLESS=1): no window, no focus stealing.
setlocal
set HERE=%~dp0
set MINI_ROOT=%HERE%..\..
set OMNI_SIDECAR=http://115.231.162.180:9012
set OMNI_BROWSER_HEADLESS=1
if not exist "%MINI_ROOT%\build\omni\logs" mkdir "%MINI_ROOT%\build\omni\logs"
cd /d "%MINI_ROOT%\examples\plugins\computer-use"
python engine.py serve --port 9022 >> "%MINI_ROOT%\build\omni\logs\engine-9022.log" 2>&1
