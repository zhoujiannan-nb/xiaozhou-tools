@echo off
rem Omni-branch MiniCode client (Go) with an isolated MINICODE_HOME on port 7501.
rem Port 7500 belongs to the separately running main-branch instance; do not touch it.
set MINICODE_HOME=D:\project_ai\mini_code_omni\build\omni\home7501
if not exist D:\project_ai\mini_code_omni\build\omni\logs mkdir D:\project_ai\mini_code_omni\build\omni\logs
cd /d D:\project_ai\mini_code_omni
build\omni\mini_code_omni.exe web -p 7501 >> D:\project_ai\mini_code_omni\build\omni\logs\omni-7501.log 2>&1
