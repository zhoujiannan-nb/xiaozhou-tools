@echo off
rem Static server for the single-file 3D simulator (http://127.0.0.1:8787/).
cd /d D:\project_ai\robot_home_sim
node server.mjs 8787 >> D:\project_ai\mini_code_omni\build\omni\logs\sim-8787.log 2>&1
