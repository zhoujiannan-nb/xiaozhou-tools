@echo off
rem Computer-use engine for the omni branch (HTTP JSON service on 9022).
rem Talks to the Qwen3.8-27B-FP8 sidecar on gpu8 (:9012) and runs the isolated
rem Chrome headless (OMNI_BROWSER_HEADLESS=1): no window, no focus stealing.
set OMNI_SIDECAR=http://115.231.162.180:9012
set OMNI_BROWSER_HEADLESS=1
if not exist D:\project_ai\mini_code_omni\build\omni\logs mkdir D:\project_ai\mini_code_omni\build\omni\logs
cd /d D:\project_ai\mini_code_omni\examples\plugins\computer-use
C:\Python314\python.exe engine.py serve --port 9022 >> D:\project_ai\mini_code_omni\build\omni\logs\engine-9022.log 2>&1
